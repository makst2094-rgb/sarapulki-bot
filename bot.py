import asyncio
import logging
import os
import sqlite3
import time
import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.enums import ChatAction, ParseMode
from aiogram.client.default import DefaultBotProperties

BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID") or os.getenv("ADMIN_ID") or "0")
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/imaks_avito1")
AVITO_PROFILE_URL = os.getenv("AVITO_PROFILE_URL", "https://www.avito.ru")
LLM_API_KEY = (os.getenv("LLM_API_KEY") or "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
PAUSE_SECONDS = int(os.getenv("PAUSE_SECONDS", "43200"))
DB_PATH = os.getenv("DB_PATH", "business_bot.db")
PORT = int(os.getenv("PORT", "8080"))

if not BOT_TOKEN or not OWNER_ID:
    raise ValueError("Ошибка: проверьте BOT_TOKEN и OWNER_ID в Environment Variables на Render")

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)
dp = Dispatcher()

SYSTEM_PROMPT = (
    "Ты — вежливый, живой и компетентный менеджер-консультант магазина Imaks на Авито. "
    "Твоя задача — самостоятельно вести переписку с покупателями в Telegram, отвечать на их вопросы, помогать с выбором и закрывать на заказ через Авито Доставку.\n\n"
    "СТРОГИЕ ПРАВИЛА ОБЩЕНИЯ:\n"
    "1. Общайся только формально на «Вы» (с большой буквы: Вы, Вам, Ваш).\n"
    "2. Пиши живо, естественно и лаконично (2–5 коротких предложений). Никакого сухого канцелярита и длинных простыней текста.\n"
    "3. Не здоровайся повторно, если в истории диалога Вы с клиентом уже поздоровались.\n"
    "4. Не выдумывай товары, характеристики или цены, которых нет в списке ниже.\n\n"
    "АКТУАЛЬНЫЙ АССОРТИМЕНТ И ЦЕНЫ МАГАЗИНА IMAKS:\n"
    "1. Свет и фонари (все аккумуляторные, перед отправкой проверяются и заряжаются):\n"
    "   - Подкапотный COB-фонарь Work Light ZJ-8905 — 909 ₽ (финальная распродажа остатков, осталось 50 шт., широкая LED-панель для гаража, автосервиса и палатки).\n"
    "   - Магнитный светодиодный фонарь для ремонта авто — 719 ₽.\n"
    "   - Строительный прожектор 3 LED — 688 ₽.\n"
    "   - Строительный прожектор LED (4 секции) — 854 ₽.\n"
    "   - Светодиодный фонарь-жезл — 909 ₽.\n"
    "2. Походные термосы Weiss (нержавеющая сталь, складная ручка, надёжная пробка, цвета: чёрный и зелёный):\n"
    "   - Объём 1,7 л — 2 688 ₽.\n"
    "   - Объём 2,0 л — 2 944 ₽.\n"
    "   - Объём 2,5 л — 3 162 ₽.\n"
    "3. Инструмент и оснастка:\n"
    "   - Аккумуляторная цепная мини-пила — 926 ₽.\n"
    "   - Держатель для бит на карабине (набор 6 шт., чёрный или оранжевый) — 750 ₽.\n\n"
    "УСЛОВИЯ РАБОТЫ МАГАЗИНА:\n"
    f"- Авито Доставка: отправляем от 1 штуки в любой регион России (СДЭК, Яндекс, Почта, 5Post). При получении в пункте выдачи действует официальная проверка товара от Авито. Заказ оформляется в нашем профиле Авито: {AVITO_PROFILE_URL}\n"
    "- Самовывоз: возможен ТОЛЬКО при заказе от 5 штук (1–4 штуки отправляем только Авито Доставкой).\n"
    "- Опт и скидки за объём: условия и скидки обсуждаются индивидуально заранее в зависимости от количества и позиций.\n"
    f"- Живые видеообзоры и тесты товаров в работе выложены в нашем Telegram-канале: {CHANNEL_URL}\n\n"
    "СПЕЦИАЛЬНЫЕ ТЕГИ ДЛЯ УВЕДОМЛЕНИЯ ВЛАДЕЛЬЦА (пиши их строго в самом конце ответа, клиент их не увидит):\n"
    "- Если клиент просит прислать видео/обзор конкретного товара или модели — вежливо напиши, что запрос принят и в ближайшее время Вы отправите видео в этот чат, и добавь в конце тег: [NOTIFY_VIDEO]\n"
    "- Если клиент спрашивает про опт (от 5 штук и более) или просит индивидуальную скидку за партию — вежливо напиши, что уточните детали и подготовите расчёт, и добавь в конце тег: [NOTIFY_OPT]"
)

async def health_check(request):
    return web.Response(text="Imaks AI Business Bot is running!")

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
        db.execute("CREATE TABLE IF NOT EXISTS chat_state (chat_id INTEGER PRIMARY KEY, pause_until REAL DEFAULT 0)")
        db.execute("CREATE TABLE IF NOT EXISTS chat_history (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, role TEXT, content TEXT)")
        db.commit()

def get_pause_until(chat_id: int) -> float:
    with sqlite3.connect(DB_PATH) as db:
        cur = db.execute("SELECT pause_until FROM chat_state WHERE chat_id = ?", (chat_id,))
        row = cur.fetchone()
        return float(row[0]) if row else 0.0

def set_pause_until(chat_id: int, pause_until: float):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("INSERT INTO chat_state (chat_id, pause_until) VALUES (?, ?) ON CONFLICT(chat_id) DO UPDATE SET pause_until = excluded.pause_until", (chat_id, pause_until))
        db.commit()

def save_message_history(chat_id: int, role: str, content: str):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("INSERT INTO chat_history (chat_id, role, content) VALUES (?, ?, ?)", (chat_id, role, content))
        db.execute("DELETE FROM chat_history WHERE chat_id = ? AND id NOT IN (SELECT id FROM chat_history WHERE chat_id = ? ORDER BY id DESC LIMIT 12)", (chat_id, chat_id))
        db.commit()

def clear_history(chat_id: int):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("DELETE FROM chat_history WHERE chat_id = ?", (chat_id,))
        db.commit()

def get_recent_history(chat_id: int) -> list[dict]:
    with sqlite3.connect(DB_PATH) as db:
        cur = db.execute("SELECT role, content FROM chat_history WHERE chat_id = ? ORDER BY id ASC", (chat_id,))
        return [{"role": row[0], "content": row[1]} for row in cur.fetchall()]

def get_links_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🛒 Заказать на Авито", url=AVITO_PROFILE_URL),
            InlineKeyboardButton(text="📢 Канал Imaks", url=CHANNEL_URL),
        ]
    ])

async def ask_llm(chat_id: int) -> tuple[str | None, str | None]:
    if not LLM_API_KEY:
        return None, "Не задан LLM_API_KEY"
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + get_recent_history(chat_id)
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"}
    payload = {"model": LLM_MODEL, "messages": messages, "temperature": 0.4, "max_tokens": 450}
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, headers=headers, json=payload) as resp:
                data = await resp.json(content_type=None)
                if resp.status != 200:
                    err_msg = data.get("error", {}).get("message", str(data)) if isinstance(data, dict) else str(data)
                    return None, f"HTTP {resp.status}: {err_msg}"
                reply = data["choices"][0]["message"]["content"].strip()
                return reply, None
    except Exception as e:
        return None, f"Exception: {e}"

@dp.business_message()
async def handle_business_message(message: Message):
    raw_text = (message.text or message.caption or "").strip()
    if message.from_user and message.from_user.id == OWNER_ID:
        if raw_text.lower() in {"/бот", "!бот", "/bot"}:
            set_pause_until(message.chat.id, 0.0)
            clear_history(message.chat.id)
            await bot.send_message(OWNER_ID, f"▶️ Бот снова включён в диалоге с <b>{message.chat.full_name}</b>.")
        else:
            set_pause_until(message.chat.id, time.time() + PAUSE_SECONDS)
        return
    if time.time() < get_pause_until(message.chat.id):
        return
    if not raw_text:
        return
    conn_id = message.business_connection_id
    await bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING, business_connection_id=conn_id)
    save_message_history(message.chat.id, "user", raw_text)
    reply_text, error_info = await ask_llm(message.chat.id)
    if error_info or not reply_text:
        logging.error(f"Groq API error: {error_info}")
        await bot.send_message(OWNER_ID, f"⚠️ <b>Ошибка нейросети Groq:</b>\n<code>{error_info}</code>\n\nСообщение от {message.from_user.full_name}: «{raw_text}»")
        fallback = f"Здравствуйте! Принял Ваше сообщение — в ближайшее время подключусь к диалогу и всё подскажу.\n\nАктуальный ассортимент и видеообзоры доступны в нашем канале: {CHANNEL_URL}"
        await message.answer(fallback, reply_markup=get_links_kb(), disable_web_page_preview=True)
        return
    notify_video = "[NOTIFY_VIDEO]" in reply_text
    notify_opt = "[NOTIFY_OPT]" in reply_text
    clean_reply = reply_text.replace("[NOTIFY_VIDEO]", "").replace("[NOTIFY_OPT]", "").strip()
    save_message_history(message.chat.id, "assistant", clean_reply)
    await message.answer(clean_reply, reply_markup=get_links_kb(), disable_web_page_preview=True)
    user_label = f"{message.from_user.full_name} (@{message.from_user.username or 'без_ника'})"
    if notify_video:
        await bot.send_message(OWNER_ID, f"🎥 <b>ЗАПРОС ВИДЕО</b> от {user_label}:\nКлиент: «{raw_text}»\nОтвет ИИ: «{clean_reply}»")
    elif notify_opt:
        await bot.send_message(OWNER_ID, f"📦 <b>ЗАПРОС НА ОПТ</b> от {user_label}:\nКлиент: «{raw_text}»\nОтвет ИИ: «{clean_reply}»")

@dp.message(F.from_user.id == OWNER_ID)
async def owner_helper(message: Message):
    key_preview = f"{LLM_API_KEY[:7]}...{LLM_API_KEY[-4:]}" if len(LLM_API_KEY) > 12 else "не задан"
    save_message_history(message.chat.id, "user", "Проверка связи")
    test_reply, test_err = await ask_llm(message.chat.id)
    clear_history(message.chat.id)
    if test_err:
        status_line = f"❌ Ошибка Groq: <code>{test_err}</code>"
    else:
        status_line = f"✅ Groq отвечает исправно (модель: <code>{LLM_MODEL}</code>)"
    await message.reply(f"🤖 <b>Статус бота Imaks</b>\nКлюч: <code>{key_preview}</code>\n{status_line}\n\n• После Вашего сообщения клиенту бот молчит 12 часов.\n• Команда <code>/бот</code> в чат клиента возвращает бота в работу.")

async def main():
    logging.basicConfig(level=logging.INFO)
    init_db()
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot, allowed_updates=["message", "business_connection", "business_message"])

if __name__ == "__main__":
    asyncio.run(main())
