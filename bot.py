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

# Переменные окружения (Render)
BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID") or os.getenv("ADMIN_ID") or "0")
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me")
AVITO_PROFILE_URL = os.getenv("AVITO_PROFILE_URL", "https://avito.ru")
PAUSE_SECONDS = int(os.getenv("PAUSE_SECONDS", "43200"))  # 12 часов паузы после вашего ручного ответа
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


# --- БАЗА ДАННЫХ (SQLITE3 С ПАМЯТЬЮ КОНТЕКСТА ДИАЛОГА) ---
def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS chat_state (
                chat_id INTEGER PRIMARY KEY,
                greeted INTEGER DEFAULT 0,
                waiting_video_model INTEGER DEFAULT 0,
                last_topic TEXT DEFAULT '',
                last_reply_type TEXT DEFAULT '',
                pause_until REAL DEFAULT 0
            )
        """)
        db.commit()


def get_chat_state(chat_id: int) -> dict:
    with sqlite3.connect(DB_PATH) as db:
        cursor = db.execute(
            "SELECT greeted, waiting_video_model, last_topic, last_reply_type, pause_until "
            "FROM chat_state WHERE chat_id = ?",
            (chat_id,)
        )
        row = cursor.fetchone()
        if row:
            return {
                "greeted": bool(row[0]),
                "waiting_video": bool(row[1]),
                "last_topic": row[2] or "",
                "last_reply_type": row[3] or "",
                "pause_until": float(row[4]),
            }
        return {
            "greeted": False,
            "waiting_video": False,
            "last_topic": "",
            "last_reply_type": "",
            "pause_until": 0.0,
        }


def update_chat_state(chat_id: int, **kwargs):
    state = get_chat_state(chat_id)
    state.update(kwargs)
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO chat_state (chat_id, greeted, waiting_video_model, last_topic, last_reply_type, pause_until)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                greeted = excluded.greeted,
                waiting_video_model = excluded.waiting_video_model,
                last_topic = excluded.last_topic,
                last_reply_type = excluded.last_reply_type,
                pause_until = excluded.pause_until
        """, (
            chat_id,
            int(state["greeted"]),
            int(state["waiting_video"]),
            state["last_topic"],
            state["last_reply_type"],
            state["pause_until"],
        ))
        db.commit()


def normalize_text(text: str) -> str:
    text = text.lower().replace("ё", "е")
    text = re.sub(r"[^a-zа-я0-9\s\-.,]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# --- АККУРАТНЫЕ КЛАВИАТУРЫ БЕЗ ПЕРЕГРУЗА ---
def get_main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔦 Фонари и свет", callback_data="cat_light"),
            InlineKeyboardButton(text="🌡 Термосы Weiss", callback_data="cat_thermos"),
        ],
        [
            InlineKeyboardButton(text="🛠 Инструмент и биты", callback_data="cat_tools"),
            InlineKeyboardButton(text="🚚 Доставка и опт", callback_data="cat_delivery"),
        ],
        [
            InlineKeyboardButton(text="🎥 Запросить видео", callback_data="req_video"),
            InlineKeyboardButton(text="🛒 Профиль на Авито", url=AVITO_PROFILE_URL),
        ]
    ])


def get_compact_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🛒 Заказать на Авито", url=AVITO_PROFILE_URL),
            InlineKeyboardButton(text="📢 Канал Imaks", url=CHANNEL_URL),
        ],
        [
            InlineKeyboardButton(text="🎥 Запросить видео", callback_data="req_video"),
            InlineKeyboardButton(text="☰ Весь каталог", callback_data="menu_main"),
        ]
    ])


# --- БАЗА ЗНАНИЙ ПО КОНКРЕТНЫМ МОДЕЛЯМ И РАЗДЕЛАМ ---
ITEMS = {
    "zj8905": (
        "🔦 <b>Подкапотный COB-фонарь Work Light ZJ-8905</b> — <b>909 ₽</b>.
"
        "Сейчас идёт распродажа остатков партии, в наличии есть. "
        "Перед отправкой каждый фонарь проверяется и заряжается. Оформить Авито Доставку с проверкой при получении можно в нашем профиле."
    ),
    "auto_lamp": (
        "🔦 <b>Магнитный светодиодный фонарь для ремонта авто</b> — <b>719 ₽</b>.
"
        "В наличии, перед отправкой проверяем заряд и все режимы. Отправляем Авито Доставкой с проверкой в пункте выдачи."
    ),
    "proj_3led": (
        "💡 <b>Строительный прожектор 3 LED</b> — <b>688 ₽</b>.
"
        "Аккумуляторный, в наличии. Перед упаковкой проверяется на работоспособность. Доступна Авито Доставка с проверкой при получении."
    ),
    "proj_4sec": (
        "💡 <b>Строительный прожектор LED (4 секции)</b> — <b>854 ₽</b>.
"
        "В наличии. Перед отправкой лично проверяем каждый экземпляр. Можно оформить Авито Доставкой с проверкой в пункте выдачи."
    ),
    "wand": (
        "🔦 <b>Светодиодный фонарь-жезл</b> — <b>909 ₽</b>.
"
        "В наличии, перед отправкой проверяется. Отправляем Авито Доставкой с официальной проверкой при получении."
    ),
    "thermos": (
        "🌡 <b>Походные термосы Weiss (нержавеющая сталь)</b> в наличии в трёх объёмах:
"
        "• <b>1,7 л</b> — 2 688 ₽
"
        "• <b>2,0 л</b> — 2 944 ₽
"
        "• <b>2,5 л</b> — 3 162 ₽
"
        "Цвета: чёрный и зелёный. Перед отправкой проверяем корпус и пробку. Доступна Авито Доставка с проверкой при получении."
    ),
    "saw": (
        "🛠 <b>Аккумуляторная цепная мини-пила</b> — <b>926 ₽</b>.
"
        "В наличии (осталась последняя). Перед отправкой проверяется. Можно оформить Авито Доставкой с проверкой в пункте выдачи."
    ),
    "bits": (
        "🛠 <b>Держатель для бит на карабине (6 шт.)</b> — <b>750 ₽</b>.
"
        "В наличии чёрный и оранжевый цвета. Отправляем Авито Доставкой с проверкой при получении."
    ),
    "cat_light": (
        "🔦 <b>Аккумуляторный свет в наличии:</b>
"
        "• Подкапотный COB-фонарь Work Light ZJ-8905 — <b>909 ₽</b>
"
        "• Магнитный фонарь для ремонта авто — <b>719 ₽</b>
"
        "• Строительный прожектор 3 LED — <b>688 ₽</b>
"
        "• Строительный прожектор LED (4 секции) — <b>854 ₽</b>
"
        "• Светодиодный фонарь-жезл — <b>909 ₽</b>

"
        "Всё новое, перед отправкой проверяем. Заказать можно с проверкой через Авито Доставку."
    ),
    "cat_tools": (
        "🛠 <b>Инструмент и оснастка в наличии:</b>
"
        "• Аккумуляторная цепная мини-пила — <b>926 ₽</b>
"
        "• Держатель для бит на карабине (6 шт.) — <b>750 ₽</b>

"
        "Отправляем Авито Доставкой с проверкой при получении."
    ),
    "cat_delivery": (
        "🚚 <b>Условия получения и заказа:</b>
"
        "• <b>Авито Доставка:</b> отправляем от 1 штуки в любой город (СДЭК, Яндекс, Почта, 5Post). Действует официальная проверка товара от Авито в пункте выдачи.
"
        "• <b>Самовывоз:</b> возможен только при заказе <b>от 5 штук</b>.
"
        "• <b>Опт:</b> условия и стоимость обсуждаются индивидуально заранее — напишите, какой товар и сколько штук Вас интересует."
    ),
}


def detect_specific_topic(norm: str) -> str:
    if any(w in norm for w in ["zj-8905", "zj8905", "work light", "подкапот", "длинн"]):
        return "zj8905"
    if any(w in norm for w in ["магнит", "автофонар", "ремонт авто"]):
        return "auto_lamp"
    if any(w in norm for w in ["3 led", "3led", "три диод", "3 диод"]):
        return "proj_3led"
    if any(w in norm for w in ["4 секц", "четыре секц", "4 led", "4led"]):
        return "proj_4sec"
    if "жезл" in norm:
        return "wand"
    if any(w in norm for w in ["термос", "weiss", "вейс", "кипяток"]):
        return "thermos"
    if any(w in norm for w in ["пил", "цепн"]):
        return "saw"
    if any(w in norm for w in ["бит", "карабин"]):
        return "bits"
    if any(w in norm for w in ["фонар", "прожектор", "свет", "ламп"]):
        return "cat_light"
    if "инструмент" in norm:
        return "cat_tools"
    return ""


# --- ОБРАБОТКА ВХОДЯЩИХ БИЗНЕС-СООБЩЕНИЙ ---
@dp.business_message()
async def handle_business_message(message: Message):
    raw_text = (message.text or message.caption or "").strip()
    norm = normalize_text(raw_text)

    # 1. Управление от имени владельца (Вас)
    if message.from_user and message.from_user.id == OWNER_ID:
        if norm in ["/бот", "!бот", "/bot", "!bot"]:
            update_chat_state(
                message.chat.id,
                greeted=False,
                waiting_video=False,
                last_topic="",
                last_reply_type="",
                pause_until=0.0,
            )
            await bot.send_message(
                OWNER_ID,
                f"▶️ Автоответчик снова включён в диалоге с <b>{message.chat.full_name}</b>."
            )
            return

        # Обычный Ваш ответ в чат -> ставим бота на паузу на 12 часов
        update_chat_state(
            message.chat.id,
            pause_until=time.time() + PAUSE_SECONDS,
            waiting_video=False,
        )
        return

    state = get_chat_state(message.chat.id)
    if time.time() < state["pause_until"]:
        return

    conn_id = message.business_connection_id

    # Имитация живого чтения и ответа
    await bot.send_chat_action(
        chat_id=message.chat.id,
        action=ChatAction.TYPING,
        business_connection_id=conn_id
    )
    await asyncio.sleep(1.1)

    # 2. Если клиент уже нажал «Запросить видео» или бот просил уточнить модель
    if state["waiting_video"]:
        update_chat_state(message.chat.id, waiting_video=False, last_reply_type="video_ok")
        await message.answer(
            "✅ Принял, спасибо! Ожидайте, пожалуйста — в ближайшее время я отправлю Вам живое видео этой модели.",
            reply_markup=get_compact_kb(),
            disable_web_page_preview=True,
        )
        await bot.send_message(
            OWNER_ID,
            f"🎥 <b>ЗАПРОС ВИДЕО</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):
"
            f"Модель: <b>«{raw_text or '[Медиафайл]'}»</b>"
        )
        return

    detected_topic = detect_specific_topic(norm)
    current_topic = detected_topic or state["last_topic"]

    # 3. Запрос видеообзора
    if any(w in norm for w in ["видео", "обзор", "тест", "вживую", "покаж", "как светит", "кружок"]):
        if current_topic:
            update_chat_state(
                message.chat.id,
                greeted=True,
                last_topic=current_topic,
                last_reply_type="video_ok",
            )
            await message.answer(
                "✅ Принял! Ожидайте, пожалуйста — в ближайшее время я отправлю Вам видеообзор в этот чат.

"
                f"Часть живых тестов также уже есть в нашем канале: {CHANNEL_URL}",
                reply_markup=get_compact_kb(),
                disable_web_page_preview=True,
            )
            await bot.send_message(
                OWNER_ID,
                f"🎥 <b>ЗАПРОС ВИДЕО</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):
"
                f"Запрос: <b>«{raw_text}»</b> (тема: {current_topic})"
            )
        else:
            update_chat_state(message.chat.id, greeted=True, waiting_video=True, last_reply_type="ask_video")
            await message.answer(
                "🎥 Уточните, пожалуйста, на какую именно модель Вам отправить видео (например: <i>подкапотный фонарь, прожектор, термос Weiss или мини-пила</i>)?",
                disable_web_page_preview=True,
            )
        return

    # 4. Вопросы про опт и торг за объём
    if any(w in norm for w in ["опт", "парти", "бригад", "сервис", "коробк"]):
        update_chat_state(message.chat.id, greeted=True, last_topic=current_topic, last_reply_type="opt")
        await message.answer(
            "📦 По оптовым заказам условия и стоимость обсуждаются индивидуально заранее.
"
            "Напишите, пожалуйста, какие именно позиции и какое количество Вас интересует — скоро подключусь и всё рассчитаю.",
            disable_web_page_preview=True,
        )
        await bot.send_message(
            OWNER_ID,
            f"🔔 <b>Запрос на ОПТ</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):
"
            f"«{raw_text}»"
        )
        return

    # 5. Вопросы про самовывоз, доставку, адрес, проверку при получении
    if any(w in norm for w in ["самовывоз", "забрат", "подъехат", "приехат", "адрес", "метро", "где вы", "откуда"]):
        update_chat_state(message.chat.id, greeted=True, last_topic=current_topic, last_reply_type="pickup")
        await message.answer(
            "📍 Самовывоз возможен только при заказе <b>от 5 штук</b>.
"
            "От 1 штуки отправляем через <b>Авито Доставку</b> (Яндекс, СДЭК, Почта, 5Post) — в пункте выдачи действует официальная проверка товара от Авито перед получением.",
            reply_markup=get_compact_kb(),
            disable_web_page_preview=True,
        )
        return

    if any(w in norm for w in ["доставк", "отправ", "сдэк", "почт", "проверк", "гарант", "брак", "возврат"]):
        update_chat_state(message.chat.id, greeted=True, last_topic=current_topic, last_reply_type="delivery")
        await message.answer(
            "🚚 Отправляем в любой регион через <b>Авито Доставку</b>. Перед упаковкой каждый товар лично проверяется, "
            "а при получении в пункте выдачи действует официальная проверка от Авито.

"
            "Оформить заказ можно в нашем профиле по кнопке ниже:",
            reply_markup=get_compact_kb(),
            disable_web_page_preview=True,
        )
        return

    # 6. Если в сообщении есть конкретный товар или категория — даём точный ответ по нему
    if detected_topic:
        update_chat_state(
            message.chat.id,
            greeted=True,
            last_topic=detected_topic,
            last_reply_type=f"item_{detected_topic}",
        )
        await message.answer(
            ITEMS[detected_topic],
            reply_markup=get_compact_kb(),
            disable_web_page_preview=True,
        )
        return

    # 7. Контекстные уточняющие вопросы («а сколько стоит?», «есть в наличии?», «торг?»)
    if any(w in norm for w in ["цен", "скольк", "стои", "почем", "прайс", "наличи", "остал", "торг", "скидк"]):
        if current_topic and current_topic in ITEMS:
            await message.answer(
                ITEMS[current_topic],
                reply_markup=get_compact_kb(),
                disable_web_page_preview=True,
            )
            return
        update_chat_state(message.chat.id, greeted=True, last_reply_type="catalog")
        await message.answer(
            "Актуальные цены и наличие собраны в разделах ниже — выберите, пожалуйста, интересующую категорию:",
            reply_markup=get_main_menu_kb(),
            disable_web_page_preview=True,
        )
        return

    # 8. Короткое приветствие без сути вопроса («Здравствуйте», «Добрый день», «Привет»)
    is_short_greeting = len(norm.split()) <= 3 and any(
        w in norm for w in ["здравств", "привет", "добр", "вечер", "утро", "день", "салют"]
    )
    if is_short_greeting and not state["greeted"]:
        update_chat_state(message.chat.id, greeted=True, last_reply_type="greeting")
        await message.answer(
            "Здравствуйте! Вас приветствует магазин <b>Imaks</b>.
"
            "Подскажите, пожалуйста, какой товар Вас интересует, или выберите раздел в меню ниже:",
            reply_markup=get_main_menu_kb(),
            disable_web_page_preview=True,
        )
        return

    # 9. Первое произвольное сообщение, не попавшее под шаблоны -> аккуратно встречаем и зовём Вас
    if not state["greeted"]:
        update_chat_state(message.chat.id, greeted=True, last_reply_type="fallback")
        await message.answer(
            "Здравствуйте! Ваше сообщение принято — в ближайшее время я подключусь к диалогу и отвечу.

"
            "Пока Вы ожидаете, можете посмотреть актуальное наличие и цены в меню ниже:",
            reply_markup=get_main_menu_kb(),
            disable_web_page_preview=True,
        )

    await bot.send_message(
        OWNER_ID,
        f"💬 <b>Сообщение от покупателя</b> {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):
"
        f"«{raw_text or '[Медиафайл]'}»"
    )


# --- ОБРАБОТКА НАЖАТИЙ НА КНОПКИ ---
@dp.callback_query(F.data.in_({"menu_main", "cat_light", "cat_thermos", "cat_tools", "cat_delivery", "req_video"}))
async def handle_menu_callbacks(callback: CallbackQuery):
    action = callback.data
    chat_id = callback.message.chat.id

    if action == "req_video":
        update_chat_state(chat_id, waiting_video=True, last_reply_type="ask_video")
        await callback.message.edit_text(
            "🎥 Напишите, пожалуйста, <b>название модели</b>, видео которой Вы хотите посмотреть "
            "(например: <i>подкапотный фонарь, прожектор, термос Weiss или мини-пила</i>).",
            reply_markup=get_compact_kb(),
            disable_web_page_preview=True,
        )
    elif action == "menu_main":
        update_chat_state(chat_id, waiting_video=False, last_reply_type="menu")
        await callback.message.edit_text(
            "Выберите интересующий раздел магазина <b>Imaks</b>:",
            reply_markup=get_main_menu_kb(),
            disable_web_page_preview=True,
        )
    elif action == "cat_thermos":
        update_chat_state(chat_id, waiting_video=False, last_topic="thermos", last_reply_type="item_thermos")
        await callback.message.edit_text(
            ITEMS["thermos"],
            reply_markup=get_compact_kb(),
            disable_web_page_preview=True,
        )
    else:
        topic_map = {"cat_light": "cat_light", "cat_tools": "cat_tools", "cat_delivery": "cat_delivery"}
        topic = topic_map[action]
        update_chat_state(chat_id, waiting_video=False, last_topic=topic, last_reply_type=topic)
        await callback.message.edit_text(
            ITEMS[topic],
            reply_markup=get_compact_kb(),
            disable_web_page_preview=True,
        )

    await callback.answer()


# --- ПОМОЩНИК В ЛИЧКЕ САМОГО БОТА ---
@dp.message(F.from_user.id == OWNER_ID)
async def owner_helper(message: Message):
    await message.reply(
        "✅ Бот магазина <b>Imaks</b> активен.
"
        "• Сюда приходят уведомления о запросах видео и опта.
"
        "• Чтобы вернуть бота в диалог после Вашего ручного ответа, отправьте в чат покупателю команду <code>/бот</code>."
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
