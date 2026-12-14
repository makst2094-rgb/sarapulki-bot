import asyncio
import logging
import os
import time
import aiosqlite
from aiohttp import web
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.enums import ChatAction, ParseMode
from aiogram.client.default import DefaultBotProperties

load_dotenv()

# Подхватываем ваши переменные из Environment Variables на Render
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


# --- МИНИ-ВЕБ-СЕРВЕР ДЛЯ RENDER (ЧТОБЫ НЕ БЫЛО ОШИБКИ ПОРТА) ---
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


# --- РАБОТА С БАЗОЙ ДАННЫХ (SQLite) ---
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS chat_state (
                chat_id INTEGER PRIMARY KEY,
                greeted INTEGER DEFAULT 0,
                pause_until REAL DEFAULT 0
            )
        """)
        await db.commit()


async def get_chat_state(chat_id: int) -> tuple[bool, float]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT greeted, pause_until FROM chat_state WHERE chat_id = ?",
            (chat_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                return bool(row[0]), float(row[1])
            return False, 0.0


async def set_chat_pause(chat_id: int, pause_until: float):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO chat_state (chat_id, greeted, pause_until)
            VALUES (?, 1, ?)
            ON CONFLICT(chat_id) DO UPDATE SET pause_until = excluded.pause_until
        """, (chat_id, pause_until))
        await db.commit()


async def mark_chat_greeted(chat_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO chat_state (chat_id, greeted, pause_until)
            VALUES (?, 1, 0)
            ON CONFLICT(chat_id) DO UPDATE SET greeted = 1
        """, (chat_id,))
        await db.commit()


# --- КЛАВИАТУРЫ ---
def get_main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔦 Фонари и свет", callback_data="cat_light"),
            InlineKeyboardButton(text="🌡 Термосы Weiss", callback_data="cat_thermos"),
        ],
        [
            InlineKeyboardButton(text="🛠 Инструмент и биты", callback_data="cat_tools"),
            InlineKeyboardButton(text="📦 Опт (от 5 шт.)", callback_data="cat_opt"),
        ],
        [
            InlineKeyboardButton(text="📢 Наш канал с обзорами", url=CHANNEL_URL),
            InlineKeyboardButton(text="🛒 Заказать на Авито", url=AVITO_PROFILE_URL),
        ]
    ])


def get_back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🛒 Перейти на Авито", url=AVITO_PROFILE_URL),
            InlineKeyboardButton(text="📢 Канал Imaks", url=CHANNEL_URL),
        ],
        [
            InlineKeyboardButton(text="⬅️ Назад в меню", callback_data="menu_main")
        ]
    ])


# --- ТЕКСТЫ КАТЕГОРИЙ ---
TEXTS = {
    "main": (
        "Здравствуйте! На связи магазин <b>Imaks</b>.\n\n"
        "Выберите интересующий раздел ниже, чтобы посмотреть актуальное наличие, "
        "или напишите ваш вопрос — я скоро подключусь к диалогу и отвечу!"
    ),
    "cat_light": (
        "🔦 <b>АККУМУЛЯТОРНЫЙ СВЕТ В НАЛИЧИИ:</b>\n\n"
        "• <b>Подкапотный COB-фонарь Work Light ZJ-8905</b> — 909 ₽ <i>(распродажа остатков, осталось 50 шт.)</i>\n"
        "• <b>Магнитный фонарь для ремонта авто</b> — 719 ₽\n"
        "• <b>Строительный прожектор 3 LED</b> — 688 ₽\n"
        "• <b>Строительный прожектор LED (4 секции)</b> — 854 ₽\n\n"
        "Живые видеотесты работы в темноте выложены в нашем канале. "
        "Оформить безопасную Авито Доставку можно в профиле магазина."
    ),
    "cat_thermos": (
        "🌡 <b>ПОХОДНЫЕ ТЕРМОСЫ WEISS (СТАЛЬ):</b>\n\n"
        "• <b>Объём 1,7 л</b> (чёрный / зелёный) — 2 688 ₽\n"
        "• <b>Объём 2,0 л</b> (чёрный / зелёный) — 2 944 ₽\n"
        "• <b>Объём 2,5 л</b> (чёрный / зелёный) — 3 162 ₽\n\n"
        "Надёжная пробка, складная ручка, отлично держат тепло на морозе. "
        "Перед отправкой каждый термос лично проверяем."
    ),
    "cat_tools": (
        "🛠 <b>ИНСТРУМЕНТ И ОСНАСТКА:</b>\n\n"
        "• <b>Аккумуляторная цепная мини-пила</b> — 926 ₽ <i>(осталась последняя!)</i>\n"
        "• <b>Держатель для бит на карабине (6 шт.)</b> чёрный / оранжевый — 750 ₽\n\n"
        "Заказать с Авито Доставкой в любой регион можно по кнопке ниже."
    ),
    "cat_opt": (
        "📦 <b>ОПТОВЫЕ ЗАКАЗЫ (ОТ 5–10 ШТУК):</b>\n\n"
        "Для автосервисов, строительных бригад и закупок на подарки делаем отдельный выгодный прайс.\n\n"
        "Напишите прямо сюда в чат, <b>какой товар и какое количество</b> вам нужно — скоро подключусь и посчитаю точную стоимость!"
    )
}


# --- БИЗНЕС-СООБЩЕНИЯ ---
@dp.business_message()
async def handle_business_message(message: Message):
    if message.from_user and message.from_user.id == OWNER_ID:
        await set_chat_pause(message.chat.id, time.time() + PAUSE_SECONDS)
        return

    greeted, pause_until = await get_chat_state(message.chat.id)
    if time.time() < pause_until:
        return

    conn_id = message.business_connection_id
    text = (message.text or message.caption or "").lower()

    await bot.send_chat_action(
        chat_id=message.chat.id,
        action=ChatAction.TYPING,
        business_connection_id=conn_id
    )
    await asyncio.sleep(1.0)

    if any(w in text for w in ["термос", "weiss", "вейс"]):
        await message.answer(TEXTS["cat_thermos"], reply_markup=get_back_kb(), disable_web_page_preview=True)
        await mark_chat_greeted(message.chat.id)
        return

    if any(w in text for w in ["фонар", "прожектор", "свет", "zj-8905", "work light"]):
        await message.answer(TEXTS["cat_light"], reply_markup=get_back_kb(), disable_web_page_preview=True)
        await mark_chat_greeted(message.chat.id)
        return

    if any(w in text for w in ["пил", "цепн", "бит", "карабин"]):
        await message.answer(TEXTS["cat_tools"], reply_markup=get_back_kb(), disable_web_page_preview=True)
        await mark_chat_greeted(message.chat.id)
        return

    if "опт" in text:
        await message.answer(TEXTS["cat_opt"], reply_markup=get_back_kb(), disable_web_page_preview=True)
        await mark_chat_greeted(message.chat.id)
        await bot.send_message(
            OWNER_ID,
            f"🔔 <b>Запрос на ОПТ</b> от {message.from_user.full_name} (@{message.from_user.username or 'без_ника'}):\n"
            f"«{message.text}»"
        )
        return

    if not greeted:
        await mark_chat_greeted(message.chat.id)
        await message.answer(
            TEXTS["main"],
            reply_markup=get_main_menu_kb(),
            disable_web_page_preview=True
        )

    await bot.send_message(
        OWNER_ID,
        f"💬 <b>Сообщение в бизнес-чате</b> от {message.from_user.full_name}:\n"
        f"«{message.text or '[Медиафайл / Кружок]'}»"
    )


# --- INLINE-КНОПКИ ---
@dp.callback_query(F.data.in_({"menu_main", "cat_light", "cat_thermos", "cat_tools", "cat_opt"}))
async def handle_menu_callbacks(callback: CallbackQuery):
    action = callback.data
    if action == "menu_main":
        await callback.message.edit_text(
            TEXTS["main"],
            reply_markup=get_main_menu_kb(),
            disable_web_page_preview=True
        )
    else:
        await callback.message.edit_text(
            TEXTS[action],
            reply_markup=get_back_kb(),
            disable_web_page_preview=True
        )
    await callback.answer()


# --- ПОМОЩНИК В ЛИЧКЕ БОТА ---
@dp.message(F.from_user.id == OWNER_ID)
async def owner_helper(message: Message):
    if message.video_note:
        await message.reply(f"🎥 <b>file_id кружка:</b>\n<code>{message.video_note.file_id}</code>")
    elif message.video:
        await message.reply(f"🎬 <b>file_id видео:</b>\n<code>{message.video.file_id}</code>")
    else:
        await message.reply(
            f"✅ Бот активен на Render!\nВаш ID: <code>{message.from_user.id}</code>"
        )


async def main():
    logging.basicConfig(level=logging.INFO)
    await init_db()
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(
        bot,
        allowed_updates=["message", "callback_query", "business_connection", "business_message"]
    )


if __name__ == "__main__":
    asyncio.run(main())
