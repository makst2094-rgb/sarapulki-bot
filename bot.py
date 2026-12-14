import asyncio
import logging
import os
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
        db.execute("""
            CREATE TABLE IF NOT EXISTS chat_state (
                chat_id INTEGER PRIMARY KEY,
                greeted INTEGER DEFAULT 0,
                waiting_video_model INTEGER DEFAULT 0,
                pause_until REAL DEFAULT 0
            )
        """)
        db.commit()

def get_chat_state(chat_id: int) -> tuple[bool, bool, float]:
    with sqlite3.connect(DB_PATH) as db:
        cursor = db.execute(
            "SELECT greeted, waiting_video_model, pause_until FROM chat_state WHERE chat_id = ?",
            (chat_id,)
        )
        row = cursor.fetchone()
        if row:
            return bool(row[0]), bool(row[1]), float(row[2])
        return False, False, 0.0

def set_chat_pause(chat_id: int, pause_until: float):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO chat_state (chat_id, greeted, waiting_video_model, pause_until)
            VALUES (?, 1, 0, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                pause_until = excluded.pause_until,
                waiting_video_model = 0
        """, (chat_id, pause_until))
        db.commit()

def reset_chat_state(chat_id: int):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO chat_state (chat_id, greeted, waiting_video_model, pause_until)
            VALUES (?, 0, 0, 0)
            ON CONFLICT(chat_id) DO UPDATE SET
                greeted = 0,
                waiting_video_model = 0,
                pause_until = 0
        """, (chat_id,))
        db.commit()

def set_waiting_video(chat_id: int, waiting: bool):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO chat_state (chat_id, greeted, waiting_video_model, pause_until)
            VALUES (?, 1, ?, 0)
            ON CONFLICT(chat_id) DO UPDATE SET
                greeted = 1,
                waiting_video_model = excluded.waiting_video_model
        """, (chat_id, int(waiting)))
        db.commit()

def mark_chat_greeted(chat_id: int):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO chat_state (chat_id, greeted, waiting_video_model, pause_until)
            VALUES (?, 1, 0, 0)
            ON CONFLICT(chat_id) DO UPDATE SET greeted = 1
        """, (chat_id,))
        db.commit()

def get_main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔦 Фонари и свет", callback_data="cat_light"),
            InlineKeyboardButton(text="🌡 Термосы Weiss", callback_data="cat_thermos"),
        ],
        [
            InlineKeyboardButton(text="🛠 Инструмент и биты", callback_data="cat_tools"),
            InlineKeyboardButton(text="🚚 Доставка, самовывоз и опт", callback_data="cat_delivery"),
        ],
        [
            InlineKeyboardButton(text="🎥 Запросить видеообзор", callback_data="req_video"),
        ],
        [
            InlineKeyboardButton(text="📢 Канал Imaks", url=CHANNEL_URL),
            InlineKeyboardButton(text="🛒 Профиль на Авито", url=AVITO_PROFILE_URL),
        ]
    ])

def get_back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎥 Запросить видео товара", callback_data="req_video"),
        ],
        [
            InlineKeyboardButton(text="🛒 Заказать на Авито", url=AVITO_PROFILE_URL),
            InlineKeyboardButton(text="📢 Канал Imaks", url=CHANNEL_URL),
        ],
        [
            InlineKeyboardButton(text="⬅️ Назад в главное меню", callback_data="menu_main")
        ]
    ])

TEXTS = {
    "main": (
        "Здравствуйте! Вас приветствует магазин <b>Imaks</b>.\n\n"
        "Выберите интересующий раздел в меню ниже, чтобы ознакомиться с актуальным наличием, ценами и условиями заказа, "
        "либо напишите Ваш вопрос — я скоро подключусь к диалогу и отвечу."
    ),
    "cat_light": (
        "🔦 <b>АККУМУЛЯТОРНЫЙ СВЕТ В НАЛИЧИИ:</b>\n\n"
        "• <b>Подкапотный COB-фонарь Work Light ZJ-8905</b> — 909 ₽ <i>(финальная распродажа остатков)</i>\n"
        "• <b>Магнитный фонарь для ремонта авто</b> — 719 ₽\n"
        "• <b>Строительный прожектор 3 LED</b> — 688 ₽\n"
        "• <b>Строительный прожектор LED (4 секции)</b> — 854 ₽\n"
        "• <b>Светодиодный фонарь-жезл</b> — 909 ₽\n\n"
        "Перед отправкой каждый фонарь обязательно проверяется и заряжается. "
        "При получении через Авито Доставку действует официальная проверка товара."
    ),
    "cat_thermos": (
        "🌡 <b>ПОХОДНЫЕ ТЕРМОСЫ WEISS (НЕРЖАВЕЮЩАЯ СТАЛЬ):</b>\n\n"
        "• <b>Объём 1,7 л</b> (чёрный / зелёный) — 2 688 ₽\n"
        "• <b>Объём 2,0 л</b> (чёрный / зелёный) — 2 944 ₽\n"
        "• <b>Объём 2,5 л</b> (чёрный / зелёный) — 3 162 ₽\n\n"
        "Каждый экземпляр проверяется на целостность корпуса и пробки перед упаковкой. "
        "Заказать можно через Авито Доставку с проверкой при получении."
    ),
    "cat_tools": (
        "🛠 <b>ИНСТРУМЕНТ И ОСНАСТКА:</b>\n\n"
        "• <b>Аккумуляторная цепная мини-пила</b> — 926 ₽\n"
        "• <b>Держатель для бит на карабине (6 шт.)</b> чёрный / оранжевый — 750 ₽\n\n"
        "Оформить заказ с проверкой при получении Вы можете в нашем профиле на Авито по кнопке ниже."
    ),
    "cat_delivery": (
        "🚚 <b>ДОСТАВКА, САМОВЫВОЗ И ОПТ:</b>\n\n"
        "• <b>Авито Доставка:</b> отправляем от 1 штуки в любой регион (СДЭК, Яндекс, Почта, 5Post). Действует официальная проверка товара от Авито в пункте выдачи.\n"
        "• <b>Самовывоз:</b> возможен только при заказе <b>от 5 штук</b>.\n"
        "• <b>Оптовые закупки:</b> условия и стоимость обсуждаются индивидуально заранее — напишите в чат интересующий объём и позиции."
    ),
    "ask_video_model": (
        "🎥 <b>ЗАПРОС ВИДЕООБЗОРА</b>\n\n"
        "Напишите, пожалуйста, <b>название или описание модели</b>, видео которой Вы хотите посмотреть "
        "(например: <i>подкапотный фонарь ZJ-8905, строительный прожектор, термос Weiss 2 л или мини-пила</i>).\n\n"
        f"Также часть живых обзоров уже опубликована в нашем Telegram-канале: {CHANNEL_URL}"
    ),
    "video_accepted": (
        "✅ <b>Запрос принят!</b>\n\n"
        "Ожидайте, пожалуйста — в ближайшее время я подключусь к диалогу и отправлю Вам живое видео выбранной модели."
    )
}

@dp.business_message()
async def handle_business_message(message: Message):
    raw_text = message.text or message.caption or ""
    text = raw_text.strip().lower()

    if message.from_user and message.from_user.id == OWNER_ID:
        if text in {"/бот", "!бот", "/bot", "!bot"}:
            reset_chat_state(message.chat.id)
            try:
                await message.delete()
            except Exception:
                pass
            await bot.send_message(
                OWNER_ID,
                f"▶️ <b>Пауза снята!</b> Бот снова активен в диалоге с <b>{message.chat.full_name}</b>."
            )
            return

        set_chat_pause(message.chat.id, time.time() + PAUSE_SECONDS)
        return

    greeted, waiting_video, pause_until = get_chat_state(message.chat.id)
    if time.time() < pause_until:
        return

    conn_id = message.business_connection_id

    await bot.send_chat_action(
        chat_id=message.chat.id,
        action=ChatAction.TYPING,
        business_connection_id=conn_id
    )
    await asyncio.sleep(1.0)

    if waiting_video:
        set_waiting_video(message.chat.id, False)
        await message.answer(TEXTS["video_accepted"], reply_markup=get_main_menu_kb(), disable_web_page_preview=True)
        await bot.send_message(
            OWNER_ID,
            f"🎥 <b>ЗАПРОС ВИДЕО</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):\n"
            f"Модель: <b>«{raw_text or '[Медиафайл]'}»</b>\n"
            f"<i>Зайдите в личку с покупателем и отправьте ролик.</i>"
        )
        return

    if any(w in text for w in ["видео", "обзор", "тест", "вживую", "покаж", "как светит"]):
        words = [w for w in text.split() if len(w) > 2]
        if len(words) >= 2:
            await message.answer(TEXTS["video_accepted"], reply_markup=get_main_menu_kb(), disable_web_page_preview=True)
            mark_chat_greeted(message.chat.id)
            await bot.send_message(
                OWNER_ID,
                f"🎥 <b>ЗАПРОС ВИДЕО</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):\n"
                f"Сообщение: <b>«{raw_text}»</b>"
            )
        else:
            set_waiting_video(message.chat.id, True)
            await message.answer(TEXTS["ask_video_model"], reply_markup=get_main_menu_kb(), disable_web_page_preview=True)
        return

    if any(w in text for w in ["доставк", "отправ", "самовывоз", "забрат", "адрес", "метро", "проверк", "гарант", "сдэк", "почт"]):
        await message.answer(TEXTS["cat_delivery"], reply_markup=get_back_kb(), disable_web_page_preview=True)
        mark_chat_greeted(message.chat.id)
        return

    if any(w in text for w in ["опт", "парти", "бригад", "сервис", "скидк", "коробк"]):
        await message.answer(TEXTS["cat_delivery"], reply_markup=get_back_kb(), disable_web_page_preview=True)
        mark_chat_greeted(message.chat.id)
        await bot.send_message(
            OWNER_ID,
            f"🔔 <b>Запрос на ОПТ / СКИДКУ</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):\n"
            f"«{raw_text}»"
        )
        return

    if any(w in text for w in ["фонар", "прожектор", "свет", "zj-8905", "work light", "жезл"]):
        await message.answer(TEXTS["cat_light"], reply_markup=get_back_kb(), disable_web_page_preview=True)
        mark_chat_greeted(message.chat.id)
        return

    if any(w in text for w in ["термос", "weiss", "вейс", "кипяток"]):
        await message.answer(TEXTS["cat_thermos"], reply_markup=get_back_kb(), disable_web_page_preview=True)
        mark_chat_greeted(message.chat.id)
        return

    if any(w in text for w in ["инструмент", "пил", "цепн", "бит", "карабин"]):
        await message.answer(TEXTS["cat_tools"], reply_markup=get_back_kb(), disable_web_page_preview=True)
        mark_chat_greeted(message.chat.id)
        return

    if not greeted:
        mark_chat_greeted(message.chat.id)
        await message.answer(
            TEXTS["main"],
            reply_markup=get_main_menu_kb(),
            disable_web_page_preview=True
        )

    await bot.send_message(
        OWNER_ID,
        f"💬 <b>Сообщение от покупателя</b> {message.from_user.full_name}:\n"
        f"«{raw_text or '[Медиафайл]'}»"
    )

@dp.callback_query(F.data.in_({"menu_main", "cat_light", "cat_thermos", "cat_tools", "cat_delivery", "req_video"}))
async def handle_menu_callbacks(callback: CallbackQuery):
    action = callback.data

    if action == "req_video":
        set_waiting_video(callback.message.chat.id, True)
        await callback.message.edit_text(
            TEXTS["ask_video_model"],
            reply_markup=get_back_kb(),
            disable_web_page_preview=True
        )
    elif action == "menu_main":
        set_waiting_video(callback.message.chat.id, False)
        await callback.message.edit_text(
            TEXTS["main"],
            reply_markup=get_main_menu_kb(),
            disable_web_page_preview=True
        )
    else:
        set_waiting_video(callback.message.chat.id, False)
        await callback.message.edit_text(
            TEXTS[action],
            reply_markup=get_back_kb(),
            disable_web_page_preview=True
        )
    await callback.answer()

@dp.message(F.from_user.id == OWNER_ID)
async def owner_helper(message: Message):
    await message.reply(
        "✅ Бот магазина <b>Imaks</b> работает!\n"
        "Команда <code>/бот</code> в любом диалоге с клиентом мгновенно снимает 12-часовую паузу."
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
