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

BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID") or os.getenv("ADMIN_ID") or "0")
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/imaks_avito1")
AVITO_PROFILE_URL = os.getenv("AVITO_PROFILE_URL", "https://www.avito.ru")
PAUSE_SECONDS = int(os.getenv("PAUSE_SECONDS", "43200"))
DB_PATH = os.getenv("DB_PATH", "business_bot.db")
PORT = int(os.getenv("PORT", "8080"))

if not BOT_TOKEN or not OWNER_ID:
    raise ValueError("Ошибка: не заданы BOT_TOKEN или OWNER_ID / ADMIN_ID в Environment Variables")

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)
dp = Dispatcher()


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


def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS chat_state ("
            "chat_id INTEGER PRIMARY KEY, "
            "greeted INTEGER DEFAULT 0, "
            "waiting_video_model INTEGER DEFAULT 0, "
            "last_topic TEXT DEFAULT '', "
            "last_bot_reply_at REAL DEFAULT 0, "
            "pause_until REAL DEFAULT 0)"
        )
        db.commit()


def get_chat_state(chat_id: int) -> dict:
    with sqlite3.connect(DB_PATH) as db:
        cursor = db.execute(
            "SELECT greeted, waiting_video_model, last_topic, last_bot_reply_at, pause_until "
            "FROM chat_state WHERE chat_id = ?",
            (chat_id,)
        )
        row = cursor.fetchone()
        if row:
            return {
                "greeted": bool(row[0]),
                "waiting_video": bool(row[1]),
                "last_topic": row[2] or "",
                "last_reply_at": float(row[3] or 0),
                "pause_until": float(row[4] or 0),
            }
        return {
            "greeted": False,
            "waiting_video": False,
            "last_topic": "",
            "last_reply_at": 0.0,
            "pause_until": 0.0,
        }


def update_chat_state(
    chat_id: int,
    greeted: bool | None = None,
    waiting_video: bool | None = None,
    last_topic: str | None = None,
    last_reply_at: float | None = None,
    pause_until: float | None = None,
):
    current = get_chat_state(chat_id)
    new_greeted = int(current["greeted"] if greeted is None else greeted)
    new_waiting = int(current["waiting_video"] if waiting_video is None else waiting_video)
    new_topic = current["last_topic"] if last_topic is None else last_topic
    new_reply_at = current["last_reply_at"] if last_reply_at is None else last_reply_at
    new_pause = current["pause_until"] if pause_until is None else pause_until

    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            "INSERT INTO chat_state (chat_id, greeted, waiting_video_model, last_topic, last_bot_reply_at, pause_until) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET "
            "greeted = excluded.greeted, "
            "waiting_video_model = excluded.waiting_video_model, "
            "last_topic = excluded.last_topic, "
            "last_bot_reply_at = excluded.last_bot_reply_at, "
            "pause_until = excluded.pause_until",
            (chat_id, new_greeted, new_waiting, new_topic, new_reply_at, new_pause)
        )
        db.commit()


def normalize_text(raw: str) -> str:
    cleaned = raw.lower().replace("ё", "е")
    cleaned = re.sub(r"[^a-zа-я0-9\s-]", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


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


def get_item_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎥 Запросить видео", callback_data="req_video"),
            InlineKeyboardButton(text="🛒 Заказать на Авито", url=AVITO_PROFILE_URL),
        ],
        [
            InlineKeyboardButton(text="⬅️ Все разделы", callback_data="menu_main")
        ]
    ])


TEXTS = {
    "main": (
        "Здравствуйте! Вас приветствует магазин <b>Imaks</b>.\n\n"
        "Подскажите, пожалуйста, какой товар Вас интересует, или выберите нужный раздел ниже — "
        "сориентирую по наличию, ценам и условиям отправки."
    ),
    "greeting_only": (
        "Здравствуйте! Рад приветствовать Вас в магазине <b>Imaks</b>.\n\n"
        "Подскажите, пожалуйста, какой товар Вас интересует? Можете выбрать раздел в меню ниже или написать название своими словами."
    ),
    "cat_light": (
        "🔦 <b>Аккумуляторный свет в наличии:</b>\n\n"
        "• <b>Подкапотный COB-фонарь Work Light ZJ-8905</b> — 909 ₽ <i>(распродажа остатков)</i>\n"
        "• <b>Магнитный фонарь для ремонта авто</b> — 719 ₽\n"
        "• <b>Строительный прожектор 3 LED</b> — 688 ₽\n"
        "• <b>Строительный прожектор LED (4 секции)</b> — 854 ₽\n"
        "• <b>Светодиодный фонарь-жезл</b> — 909 ₽\n\n"
        "Перед отправкой каждый фонарь проверяется и заряжается. Оформить можно через Авито Доставку с проверкой при получении."
    ),
    "item_zj8905": (
        "🔦 <b>Подкапотный COB-фонарь Work Light ZJ-8905</b>\n\n"
        "• <b>Цена:</b> 909 ₽ <i>(распродаём остатки партии)</i>\n"
        "• <b>Особенности:</b> широкая светодиодная панель, встроенный аккумулятор, удобное крепление под капот, в гараж или палатку.\n\n"
        "Перед отправкой проверяем заряд и работу. Доступна Авито Доставка с проверкой в пункте выдачи."
    ),
    "item_auto_lamp": (
        "🔦 <b>Светодиодный фонарь для ремонта авто (магнитный)</b>\n\n"
        "• <b>Цена:</b> 719 ₽\n"
        "• <b>Особенности:</b> встроенный аккумулятор и магнитное крепление — удобно фиксировать на кузове или в гараже.\n\n"
        "Перед отправкой проверяется. Можно заказать через Авито Доставку с проверкой при получении."
    ),
    "item_proj": (
        "💡 <b>Строительные аккумуляторные прожекторы LED:</b>\n\n"
        "• <b>Прожектор 3 LED</b> — 688 ₽\n"
        "• <b>Прожектор LED (4 секции)</b> — 854 ₽\n\n"
        "Яркий рабочий свет для стройки, гаража и выездов. Перед отправкой проверяются, доступна Авито Доставка с проверкой при получении."
    ),
    "cat_thermos": (
        "🌡 <b>Походные термосы Weiss (нержавеющая сталь):</b>\n\n"
        "• <b>1,7 л</b> (чёрный / зелёный) — 2 688 ₽\n"
        "• <b>2,0 л</b> (чёрный / зелёный) — 2 944 ₽\n"
        "• <b>2,5 л</b> (чёрный / зелёный) — 3 162 ₽\n\n"
        "Прочный стальной корпус, надёжная пробка и складная ручка. Перед упаковкой каждый термос проверяется на отсутствие дефектов."
    ),
    "cat_tools": (
        "🛠 <b>Инструмент и оснастка в наличии:</b>\n\n"
        "• <b>Аккумуляторная цепная мини-пила</b> — 926 ₽\n"
        "• <b>Держатель для бит на карабине (6 шт.)</b> чёрный / оранжевый — 750 ₽\n\n"
        "Заказать с официальной проверкой при получении можно через наш профиль на Авито."
    ),
    "cat_delivery": (
        "🚚 <b>Условия получения, самовывоза и проверки:</b>\n\n"
        "• <b>Авито Доставка:</b> отправляем от 1 штуки в любой регион (СДЭК, Яндекс, Почта, 5Post). Действует официальная проверка товара от Авито в пункте выдачи.\n"
        "• <b>Самовывоз:</b> возможен только при заказе <b>от 5 штук</b>.\n"
        "• <b>Оптовые заказы:</b> условия и скидка обсуждаются заранее индивидуально."
    ),
    "ask_video_model": (
        "🎥 Подскажите, пожалуйста, <b>название или описание модели</b>, видео которой Вы хотите посмотреть "
        "(например: <i>подкапотный фонарь, прожектор, термос Weiss или мини-пила</i>)?\n\n"
        f"Также часть готовых обзоров уже выложена в нашем канале: {CHANNEL_URL}"
    ),
    "video_accepted": (
        "✅ Запрос принят! Ожидайте, пожалуйста — в ближайшее время я подключусь к диалогу и отправлю Вам живое видео выбранной модели."
    ),
    "opt_accepted": (
        "📦 По оптовым заказам условия и стоимость согласовываются индивидуально заранее.\n\n"
        "Напишите, пожалуйста, какие позиции и в каком количестве Вас интересуют — я скоро подключусь и рассчитаю для Вас предложение."
    ),
    "fallback": (
        "Спасибо за обращение! Я передал Ваш вопрос — скоро подключусь к диалогу и отвечу лично.\n\n"
        "А пока Вы можете посмотреть актуальный ассортимент и цены в меню ниже."
    )
}


@dp.business_message()
async def handle_business_message(message: Message):
    raw_text = message.text or message.caption or ""
    clean = normalize_text(raw_text)

    if message.from_user and message.from_user.id == OWNER_ID:
        if raw_text.strip().lower() in {"/бот", "!бот", "/bot", "!bot"}:
            update_chat_state(
                message.chat.id,
                greeted=False,
                waiting_video=False,
                last_topic="",
                pause_until=0.0
            )
            await bot.send_message(
                OWNER_ID,
                f"▶️ Автопомощник снова <b>включён</b> в диалоге с {message.chat.full_name or message.chat.id}."
            )
            return

        update_chat_state(message.chat.id, pause_until=time.time() + PAUSE_SECONDS, waiting_video=False)
        return

    state = get_chat_state(message.chat.id)
    now = time.time()

    if now < state["pause_until"]:
        return

    if now - state["last_reply_at"] < 2.5:
        return

    conn_id = message.business_connection_id

    await bot.send_chat_action(
        chat_id=message.chat.id,
        action=ChatAction.TYPING,
        business_connection_id=conn_id
    )
    await asyncio.sleep(0.9)

    if state["waiting_video"]:
        update_chat_state(message.chat.id, greeted=True, waiting_video=False, last_reply_at=time.time())
        await message.answer(TEXTS["video_accepted"], reply_markup=get_item_kb(), disable_web_page_preview=True)
        await bot.send_message(
            OWNER_ID,
            f"🎥 <b>ЗАПРОС ВИДЕО</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):\n"
            f"Модель: <b>«{raw_text or '[Медиафайл]'}»</b>"
        )
        return

    if any(w in clean for w in ["видео", "обзор", "тест", "вживую", "покаж", "как светит", "как работает"]):
        topic_hint = state["last_topic"]
        words = [w for w in clean.split() if len(w) > 2]
        if len(words) >= 2 or topic_hint:
            model_info = raw_text if len(words) >= 2 else f"{raw_text} (контекст: {topic_hint})"
            update_chat_state(message.chat.id, greeted=True, waiting_video=False, last_reply_at=time.time())
            await message.answer(TEXTS["video_accepted"], reply_markup=get_item_kb(), disable_web_page_preview=True)
            await bot.send_message(
                OWNER_ID,
                f"🎥 <b>ЗАПРОС ВИДЕО</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):\n"
                f"Запрос: <b>«{model_info}»</b>"
            )
        else:
            update_chat_state(message.chat.id, greeted=True, waiting_video=True, last_reply_at=time.time())
            await message.answer(TEXTS["ask_video_model"], reply_markup=get_item_kb(), disable_web_page_preview=True)
        return

    if any(w in clean for w in ["самовывоз", "забрат", "подъехат", "адрес", "метро", "откуда", "доставк", "отправ", "проверк", "гарант", "сдэк", "почт", "брак", "возврат"]):
        update_chat_state(message.chat.id, greeted=True, last_reply_at=time.time())
        await message.answer(TEXTS["cat_delivery"], reply_markup=get_item_kb(), disable_web_page_preview=True)
        return

    if any(w in clean for w in ["опт", "парти", "бригад", "сервис", "скидк", "коробк"]):
        update_chat_state(message.chat.id, greeted=True, last_reply_at=time.time())
        await message.answer(TEXTS["opt_accepted"], reply_markup=get_item_kb(), disable_web_page_preview=True)
        await bot.send_message(
            OWNER_ID,
            f"🔔 <b>Запрос на ОПТ / СКИДКУ</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):\n"
            f"«{raw_text}»"
        )
        return

    if any(w in clean for w in ["zj 8905", "zj8905", "work light", "подкапот"]):
        update_chat_state(message.chat.id, greeted=True, last_topic="Подкапотный фонарь ZJ-8905", last_reply_at=time.time())
        await message.answer(TEXTS["item_zj8905"], reply_markup=get_item_kb(), disable_web_page_preview=True)
        return

    if any(w in clean for w in ["магнит", "ремонт авто", "автофонар"]):
        update_chat_state(message.chat.id, greeted=True, last_topic="Магнитный фонарь для авто", last_reply_at=time.time())
        await message.answer(TEXTS["item_auto_lamp"], reply_markup=get_item_kb(), disable_web_page_preview=True)
        return

    if "прожектор" in clean:
        update_chat_state(message.chat.id, greeted=True, last_topic="Строительный прожектор LED", last_reply_at=time.time())
        await message.answer(TEXTS["item_proj"], reply_markup=get_item_kb(), disable_web_page_preview=True)
        return

    if any(w in clean for w in ["фонар", "свет", "жезл"]):
        update_chat_state(message.chat.id, greeted=True, last_topic="Аккумуляторные фонари", last_reply_at=time.time())
        await message.answer(TEXTS["cat_light"], reply_markup=get_item_kb(), disable_web_page_preview=True)
        return

    if any(w in clean for w in ["термос", "weiss", "вейс", "кипяток"]):
        update_chat_state(message.chat.id, greeted=True, last_topic="Термосы Weiss", last_reply_at=time.time())
        await message.answer(TEXTS["cat_thermos"], reply_markup=get_item_kb(), disable_web_page_preview=True)
        return

    if any(w in clean for w in ["инструмент", "пил", "цепн", "бит", "карабин"]):
        update_chat_state(message.chat.id, greeted=True, last_topic="Инструмент и оснастка", last_reply_at=time.time())
        await message.answer(TEXTS["cat_tools"], reply_markup=get_item_kb(), disable_web_page_preview=True)
        return

    if any(w in clean for w in ["цен", "почем", "скольк", "стои", "наличи", "остал", "актуальн", "прайс"]):
        topic = state["last_topic"]
        if topic == "Подкапотный фонарь ZJ-8905":
            reply_text = TEXTS["item_zj8905"]
            kb = get_item_kb()
        elif topic == "Магнитный фонарь для авто":
            reply_text = TEXTS["item_auto_lamp"]
            kb = get_item_kb()
        elif topic == "Строительный прожектор LED":
            reply_text = TEXTS["item_proj"]
            kb = get_item_kb()
        elif topic == "Термосы Weiss":
            reply_text = TEXTS["cat_thermos"]
            kb = get_item_kb()
        elif topic == "Инструмент и оснастка":
            reply_text = TEXTS["cat_tools"]
            kb = get_item_kb()
        else:
            reply_text = TEXTS["main"]
            kb = get_main_menu_kb()
        update_chat_state(message.chat.id, greeted=True, last_reply_at=time.time())
        await message.answer(reply_text, reply_markup=kb, disable_web_page_preview=True)
        return

    greetings = {"привет", "здравствуйте", "добрый день", "добрый вечер", "доброе утро", "хай", "здарова"}
    if clean in greetings and not state["greeted"]:
        update_chat_state(message.chat.id, greeted=True, last_reply_at=time.time())
        await message.answer(TEXTS["greeting_only"], reply_markup=get_main_menu_kb(), disable_web_page_preview=True)
        return

    if not state["greeted"]:
        update_chat_state(message.chat.id, greeted=True, last_reply_at=time.time())
        await message.answer(TEXTS["main"], reply_markup=get_main_menu_kb(), disable_web_page_preview=True)
    else:
        update_chat_state(message.chat.id, last_reply_at=time.time())
        await message.answer(TEXTS["fallback"], reply_markup=get_main_menu_kb(), disable_web_page_preview=True)

    await bot.send_message(
        OWNER_ID,
        f"💬 <b>Сообщение от покупателя</b> {message.from_user.full_name}:\n"
        f"«{raw_text or '[Медиафайл]'}»"
    )


@dp.callback_query(F.data.in_({"menu_main", "cat_light", "cat_thermos", "cat_tools", "cat_delivery", "req_video"}))
async def handle_menu_callbacks(callback: CallbackQuery):
    action = callback.data
    chat_id = callback.message.chat.id

    if action == "req_video":
        update_chat_state(chat_id, waiting_video=True)
        await callback.message.edit_text(
            TEXTS["ask_video_model"],
            reply_markup=get_item_kb(),
            disable_web_page_preview=True
        )
    elif action == "menu_main":
        update_chat_state(chat_id, waiting_video=False)
        await callback.message.edit_text(
            TEXTS["main"],
            reply_markup=get_main_menu_kb(),
            disable_web_page_preview=True
        )
    else:
        topic_map = {
            "cat_light": "Аккумуляторные фонари",
            "cat_thermos": "Термосы Weiss",
            "cat_tools": "Инструмент и оснастка",
            "cat_delivery": "",
        }
        update_chat_state(chat_id, waiting_video=False, last_topic=topic_map.get(action, ""))
        await callback.message.edit_text(
            TEXTS[action],
            reply_markup=get_item_kb(),
            disable_web_page_preview=True
        )
    await callback.answer()


@dp.message(F.from_user.id == OWNER_ID)
async def owner_helper(message: Message):
    await message.reply(
        "✅ Бот магазина <b>Imaks</b> активен!\n"
        "• Уведомления о запросах видео и опта приходят сюда.\n"
        "• Чтобы вернуть бота в диалог после Вашего ответа, отправьте в чат с покупателем команду <code>/бот</code>."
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
