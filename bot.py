import asyncio
import logging
import os
import re
import sqlite3
import time
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.enums import ChatAction, ParseMode
from aiogram.client.default import DefaultBotProperties

# Переменные окружения (подхватываются с Render)
BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID") or os.getenv("ADMIN_ID") or "0")
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me")
AVITO_PROFILE_URL = os.getenv("AVITO_PROFILE_URL", "https://avito.ru")
PAUSE_SECONDS = int(os.getenv("PAUSE_SECONDS", "43200"))
DB_PATH = os.getenv("DB_PATH", "business_bot.db")
PORT = int(os.getenv("PORT", "8080"))

if not BOT_TOKEN or not OWNER_ID:
    raise ValueError("Ошибка: проверьте BOT_TOKEN и ADMIN_ID / OWNER_ID в Environment Variables на Render")

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)
dp = Dispatcher()


# --- МИНИ-ВЕБ-СЕРВЕР ДЛЯ RENDER ---
async def health_check(request):
    return web.Response(text="Imaks Business Bot is running!")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logging.info(f"Web server started on port {PORT}")


# --- БАЗА ДАННЫХ (SQLITE3 С КОНТЕКСТОМ ДИАЛОГА) ---
def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS chat_state (
                chat_id INTEGER PRIMARY KEY,
                greeted INTEGER DEFAULT 0,
                waiting_video_model INTEGER DEFAULT 0,
                pause_until REAL DEFAULT 0,
                last_topic TEXT DEFAULT ''
            )
        """)
        db.commit()


def get_chat_state(chat_id: int) -> tuple[bool, bool, float, str]:
    with sqlite3.connect(DB_PATH) as db:
        cursor = db.execute(
            "SELECT greeted, waiting_video_model, pause_until, last_topic FROM chat_state WHERE chat_id = ?",
            (chat_id,)
        )
        row = cursor.fetchone()
        if row:
            return bool(row[0]), bool(row[1]), float(row[2]), str(row[3] or "")
        return False, False, 0.0, ""


def set_chat_pause(chat_id: int, pause_until: float):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO chat_state (chat_id, greeted, waiting_video_model, pause_until, last_topic)
            VALUES (?, 1, 0, ?, '')
            ON CONFLICT(chat_id) DO UPDATE SET
                pause_until = excluded.pause_until,
                waiting_video_model = 0
        """, (chat_id, pause_until))
        db.commit()


def reset_chat_pause(chat_id: int):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO chat_state (chat_id, greeted, waiting_video_model, pause_until, last_topic)
            VALUES (?, 0, 0, 0, '')
            ON CONFLICT(chat_id) DO UPDATE SET
                greeted = 0,
                waiting_video_model = 0,
                pause_until = 0,
                last_topic = ''
        """, (chat_id,))
        db.commit()


def update_chat_progress(chat_id: int, greeted: bool = True, waiting_video: bool = False, last_topic: str | None = None):
    _, _, _, current_topic = get_chat_state(chat_id)
    topic_to_save = last_topic if last_topic is not None else current_topic
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO chat_state (chat_id, greeted, waiting_video_model, pause_until, last_topic)
            VALUES (?, ?, ?, 0, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                greeted = excluded.greeted,
                waiting_video_model = excluded.waiting_video_model,
                last_topic = excluded.last_topic
        """, (chat_id, int(greeted), int(waiting_video), topic_to_save))
        db.commit()


def normalize_text(raw: str) -> str:
    t = raw.lower().replace("ё", "е")
    t = re.sub(r"[^a-zа-я0-9\s-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# --- КЛАВИАТУРЫ ---
def get_main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔦 Фонари и свет", callback_data="cat_light"),
            InlineKeyboardButton(text="🌡 Термосы Weiss", callback_data="cat_thermos"),
        ],
        [
            InlineKeyboardButton(text="🛠 Инструмент и биты", callback_data="cat_tools"),
            InlineKeyboardButton(text="🚚 Доставка и самовывоз", callback_data="cat_delivery"),
        ],
        [
            InlineKeyboardButton(text="🎥 Запросить видео товара", callback_data="req_video"),
        ],
        [
            InlineKeyboardButton(text="📢 Канал Imaks", url=CHANNEL_URL),
            InlineKeyboardButton(text="🛒 Профиль на Авито", url=AVITO_PROFILE_URL),
        ]
    ])


def get_compact_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🛒 Заказать на Авито", url=AVITO_PROFILE_URL),
            InlineKeyboardButton(text="🎥 Запросить видео", callback_data="req_video"),
        ],
        [
            InlineKeyboardButton(text="⬅️ Весь каталог", callback_data="menu_main")
        ]
    ])


# --- ЖИВЫЕ И ЛАКОНИЧНЫЕ ОТВЕТЫ НА «ВЫ» ---
TEXTS = {
    "main": (
        "Здравствуйте! На связи магазин <b>Imaks</b>.

"
        "Подскажите, пожалуйста, какой товар Вас интересует, или выберите нужный раздел в меню ниже:"
    ),
    "cat_light": (
        "🔦 <b>Аккумуляторный свет в наличии:</b>

"
        "• Подкапотный COB-фонарь <b>Work Light ZJ-8905</b> — <b>909 ₽</b> <i>(остатки партии)</i>
"
        "• Магнитный фонарь для ремонта авто — <b>719 ₽</b>
"
        "• Строительный прожектор <b>3 LED</b> — <b>688 ₽</b>
"
        "• Строительный прожектор <b>LED (4 секции)</b> — <b>854 ₽</b>
"
        "• Светодиодный фонарь-жезл — <b>909 ₽</b>

"
        "Перед отправкой каждый фонарь проверяем и заряжаем. При получении через Авито Доставку также есть официальная проверка."
    ),
    "cat_thermos": (
        "🌡 <b>Походные термосы Weiss (нержавеющая сталь):</b>

"
        "• <b>1,7 л</b> (чёрный / зелёный) — <b>2 688 ₽</b>
"
        "• <b>2,0 л</b> (чёрный / зелёный) — <b>2 944 ₽</b>
"
        "• <b>2,5 л</b> (чёрный / зелёный) — <b>3 162 ₽</b>

"
        "Каждый термос проверяем на целостность корпуса и пробки перед упаковкой. Отправляем Авито Доставкой с проверкой при получении."
    ),
    "cat_tools": (
        "🛠 <b>Инструмент и оснастка в наличии:</b>

"
        "• Аккумуляторная цепная мини-пила — <b>926 ₽</b>
"
        "• Держатель для бит на карабине (6 шт., чёрный / оранжевый) — <b>750 ₽</b>

"
        "Оформить заказ с проверкой в пункте выдачи можно через наш профиль на Авито."
    ),
    "cat_delivery": (
        "🚚 <b>Условия получения и заказа:</b>

"
        "• <b>Авито Доставка:</b> отправляем от 1 штуки (СДЭК, Яндекс, Почта, 5Post) с официальной проверкой товара при получении.
"
        "• <b>Самовывоз:</b> возможен только при заказе <b>от 5 штук</b>.
"
        "• <b>Опт:</b> условия обсуждаем заранее индивидуально — напишите интересующий объём."
    ),
    "ask_video_model": (
        "🎥 Напишите, пожалуйста, <b>название или описание модели</b>, видео которой Вы хотите посмотреть "
        "(например: <i>подкапотный фонарь ZJ-8905, прожектор или термос Weiss</i>)."
    ),
    "video_accepted": (
        "✅ Принял! Ожидайте, пожалуйста — в ближайшее время отправлю Вам живое видео выбранной модели в этот чат."
    ),
}

TOPIC_DETAILS = {
    "zj8905": "🔦 Подкапотный COB-фонарь <b>Work Light ZJ-8905</b> сейчас в наличии по финальной цене <b>909 ₽</b> (распродажа остатков). Перед отправкой проверяем заряд и работу.",
    "auto_lamp": "🔦 Магнитный светодиодный фонарь для ремонта авто в наличии — <b>719 ₽</b>. Удобно крепится на капот или кузов, перед отправкой проверяем.",
    "proj_3": "💡 Строительный аккумуляторный прожектор <b>3 LED</b> в наличии — <b>688 ₽</b>.",
    "proj_4": "💡 Строительный аккумуляторный прожектор <b>LED (4 секции)</b> в наличии — <b>854 ₽</b>.",
    "wand": "🔦 Светодиодный фонарь-жезл в наличии — <b>909 ₽</b>.",
    "thermos": "🌡 Походные стальные термосы <b>Weiss</b> в наличии в чёрном и зелёном цветах: <b>1,7 л</b> (2 688 ₽), <b>2,0 л</b> (2 944 ₽) и <b>2,5 л</b> (3 162 ₽).",
    "saw": "🛠 Аккумуляторная цепная мини-пила сейчас в наличии по скидке — <b>926 ₽</b>.",
    "bits": "🛠 Держатель для бит на карабине (на 6 бит, чёрный или оранжевый) в наличии — <b>750 ₽</b>.",
}


# --- ОБРАБОТКА ВХОДЯЩИХ БИЗНЕС-СООБЩЕНИЙ ---
@dp.business_message()
async def handle_business_message(message: Message):
    raw_text = (message.text or message.caption or "").strip()
    clean = normalize_text(raw_text)

    # 1. Управление от Вашего имени
    if message.from_user and message.from_user.id == OWNER_ID:
        if raw_text.lower() in {"/бот", "!бот", "/bot", "!bot"}:
            reset_chat_pause(message.chat.id)
            await bot.send_message(
                OWNER_ID,
                f"▶️ Бот снова включён в диалоге с <b>{message.chat.full_name}</b>."
            )
            return

        set_chat_pause(message.chat.id, time.time() + PAUSE_SECONDS)
        return

    greeted, waiting_video, pause_until, last_topic = get_chat_state(message.chat.id)
    if time.time() < pause_until:
        return

    conn_id = message.business_connection_id
    await bot.send_chat_action(
        chat_id=message.chat.id,
        action=ChatAction.TYPING,
        business_connection_id=conn_id
    )
    await asyncio.sleep(0.9)

    # 2. Если бот ждал от клиента уточнение модели для видео
    if waiting_video:
        update_chat_progress(message.chat.id, greeted=True, waiting_video=False)
        await message.answer(TEXTS["video_accepted"], reply_markup=get_compact_kb(), disable_web_page_preview=True)
        await bot.send_message(
            OWNER_ID,
            f"🎥 <b>ЗАПРОС ВИДЕО</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):
"
            f"Модель: <b>«{raw_text or '[Медиафайл]'}»</b>"
        )
        return

    # 3. Запрос видеообзора
    if any(w in clean for w in ["видео", "обзор", "тест", "вживую", "покаж", "как светит"]):
        words = [w for w in clean.split() if len(w) > 2]
        if len(words) >= 2 or last_topic:
            model_hint = raw_text if len(words) >= 2 else f"{raw_text} (контекст: {last_topic})"
            update_chat_progress(message.chat.id, greeted=True, waiting_video=False)
            await message.answer(TEXTS["video_accepted"], reply_markup=get_compact_kb(), disable_web_page_preview=True)
            await bot.send_message(
                OWNER_ID,
                f"🎥 <b>ЗАПРОС ВИДЕО</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):
"
                f"Запрос: <b>«{model_hint}»</b>"
            )
        else:
            update_chat_progress(message.chat.id, greeted=True, waiting_video=True)
            await message.answer(TEXTS["ask_video_model"], reply_markup=get_compact_kb(), disable_web_page_preview=True)
        return

    # 4. Вопросы про самовывоз, доставку, сроки и проверку от Авито
    if any(w in clean for w in ["доставк", "отправ", "самовывоз", "забрат", "подъехат", "адрес", "метро", "проверк", "гарант", "сдэк", "почт", "сегодн"]):
        update_chat_progress(message.chat.id, greeted=True)
        await message.answer(TEXTS["cat_delivery"], reply_markup=get_compact_kb(), disable_web_page_preview=True)
        return

    # 5. Вопросы про опт и торг
    if any(w in clean for w in ["опт", "парти", "бригад", "сервис", "скидк", "дешевл", "торг", "коробк"]):
        update_chat_progress(message.chat.id, greeted=True)
        await message.answer(
            "По оптовым заказам (от 5–10 штук) условия и скидку согласовываем индивидуально. Напишите, пожалуйста, какие позиции и в каком количестве Вам нужны — скоро подключусь и посчитаю.",
            reply_markup=get_compact_kb(),
            disable_web_page_preview=True
        )
        await bot.send_message(
            OWNER_ID,
            f"🔔 <b>Запрос на ОПТ / СКИДКУ</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):
"
            f"«{raw_text}»"
        )
        return

    # 6. Определяем конкретную модель товара
    detected_topic = None
    if any(w in clean for w in ["zj-8905", "zj8905", "work light", "подкапот"]):
        detected_topic = "zj8905"
    elif any(w in clean for w in ["магнит", "ремонт авто", "автофонар"]):
        detected_topic = "auto_lamp"
    elif any(w in clean for w in ["3 led", "3led"]):
        detected_topic = "proj_3"
    elif any(w in clean for w in ["4 секц", "4led", "4 led"]):
        detected_topic = "proj_4"
    elif "жезл" in clean:
        detected_topic = "wand"
    elif any(w in clean for w in ["термос", "weiss", "вейс", "кипяток"]):
        detected_topic = "thermos"
    elif any(w in clean for w in ["пил", "цепн"]):
        detected_topic = "saw"
    elif any(w in clean for w in ["бит", "карабин"]):
        detected_topic = "bits"

    if detected_topic:
        update_chat_progress(message.chat.id, greeted=True, last_topic=detected_topic)
        await message.answer(TOPIC_DETAILS[detected_topic], reply_markup=get_compact_kb(), disable_web_page_preview=True)
        return

    # 7. Общие категории (если модель не уточнили)
    if any(w in clean for w in ["фонар", "прожектор", "свет"]):
        update_chat_progress(message.chat.id, greeted=True, last_topic="light")
        await message.answer(TEXTS["cat_light"], reply_markup=get_compact_kb(), disable_web_page_preview=True)
        return

    if any(w in clean for w in ["инструмент", "оснастк"]):
        update_chat_progress(message.chat.id, greeted=True, last_topic="tools")
        await message.answer(TEXTS["cat_tools"], reply_markup=get_compact_kb(), disable_web_page_preview=True)
        return

    # 8. Уточняющий вопрос про цену/наличие с учётом предыдущего контекста
    if any(w in clean for w in ["цен", "почем", "скольк", "стои", "наличи", "остал", "ест"]):
        if last_topic in TOPIC_DETAILS:
            await message.answer(TOPIC_DETAILS[last_topic], reply_markup=get_compact_kb(), disable_web_page_preview=True)
            return
        update_chat_progress(message.chat.id, greeted=True)
        await message.answer(
            "Актуальные цены и наличие по всем категориям собраны в меню ниже — выберите нужный раздел или напишите название товара:",
            reply_markup=get_main_menu_kb(),
            disable_web_page_preview=True
        )
        return

    # 9. Первое приветствие (только один раз на диалог)
    if not greeted:
        update_chat_progress(message.chat.id, greeted=True)
        await message.answer(TEXTS["main"], reply_markup=get_main_menu_kb(), disable_web_page_preview=True)

    await bot.send_message(
        OWNER_ID,
        f"💬 <b>Сообщение от покупателя</b> {message.from_user.full_name}:
"
        f"«{raw_text or '[Медиафайл]'}»"
    )


# --- НАЖАТИЯ НА КНОПКИ ---
@dp.callback_query(F.data.in_({"menu_main", "cat_light", "cat_thermos", "cat_tools", "cat_delivery", "req_video"}))
async def handle_menu_callbacks(callback: CallbackQuery):
    action = callback.data

    if action == "req_video":
        update_chat_progress(callback.message.chat.id, greeted=True, waiting_video=True)
        await callback.message.edit_text(
            TEXTS["ask_video_model"],
            reply_markup=get_compact_kb(),
            disable_web_page_preview=True
        )
    elif action == "menu_main":
        update_chat_progress(callback.message.chat.id, greeted=True, waiting_video=False)
        await callback.message.edit_text(
            TEXTS["main"],
            reply_markup=get_main_menu_kb(),
            disable_web_page_preview=True
        )
    else:
        topic_map = {"cat_light": "light", "cat_thermos": "thermos", "cat_tools": "tools"}
        update_chat_progress(
            callback.message.chat.id,
            greeted=True,
            waiting_video=False,
            last_topic=topic_map.get(action)
        )
        await callback.message.edit_text(
            TEXTS[action],
            reply_markup=get_compact_kb(),
            disable_web_page_preview=True
        )
    await callback.answer()


# --- ЛИЧКА С БОТОМ ---
@dp.message(F.from_user.id == OWNER_ID)
async def owner_helper(message: Message):
    await message.reply(
        "✅ Бот магазина <b>Imaks</b> работает!
"
        "• Сюда приходят уведомления о запросах видео и опта.
"
        "• Чтобы вернуть бота в работу в диалоге с клиентом после Вашего ответа, отправьте в чат команду <code>/бот</code>."
    )


async def main():
    logging.basicConfig(level=logging.INFO)
    init_db()
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(
        bot,
        allowed_updates=["message", "callback_query", "business_connection", "business_message"]
    )


if __name__ == "__main__":
    asyncio.run(main())
