import asyncio
import json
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
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1/chat/completions")
LLM_MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/imaks_avito1")
AVITO_PROFILE_URL = os.getenv("AVITO_PROFILE_URL", "https://www.avito.ru")
PAUSE_SECONDS = int(os.getenv("PAUSE_SECONDS", "43200"))
DB_PATH = os.getenv("DB_PATH", "business_bot.db")
PORT = int(os.getenv("PORT", "8080"))

if not BOT_TOKEN or not OWNER_ID:
    raise ValueError("Ошибка: не заданы BOT_TOKEN или OWNER_ID в Environment Variables на Render")

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

SYSTEM_PROMPT = f"""Ты — вежливый, живой и толковый менеджер магазина Imaks в Telegram.
Общайся с покупателями исключительно на «Вы», уважительно, коротко и по делу (максимум 2–4 предложения, без длинных простыней и канцелярита). Не используй HTML-теги в ответах, пиши простым текстом.

АССОРТИМЕНТ И ЦЕНЫ В НАЛИЧИИ:
1. Аккумуляторный свет:
- Подкапотный COB-фонарь Work Light ZJ-8905: 909 руб. (финальная распродажа остатков партии, осталось 50 шт.).
- Магнитный фонарь для ремонта авто: 719 руб.
- Строительный прожектор 3 LED: 688 руб.
- Строительный прожектор LED (4 секции): 854 руб.
- Светодиодный фонарь-жезл: 909 руб.
2. Походные термосы Weiss (нержавеющая сталь, цвета чёрный и зелёный):
- Объём 1,7 л: 2 688 руб.
- Объём 2,0 л: 2 944 руб.
- Объём 2,5 л: 3 162 руб.
3. Инструмент и оснастка:
- Аккумуляторная цепная мини-пила: 926 руб. (осталась последняя).
- Держатель для бит на карабине (6 шт., чёрный / оранжевый): 750 руб.

ПРАВИЛА МАГАЗИНА IMAKS:
- Доставка: отправляем от 1 штуки в любой регион через Авито Доставку (СДЭК, Яндекс, Почта, 5Post). При получении действует официальная проверка товара от Авито в пункте выдачи.
- Перед отправкой каждый товар лично проверяется на работоспособность, заряд и целостность.
- Самовывоз: возможен ТОЛЬКО при заказе от 5 штук (если просят 1–4 штуки самовывозом — вежливо объясни это правило и предложи оформить Авито Доставку с проверкой).
- Опт и скидки: от 5–10 штук условия и цены обсуждаются индивидуально заранее.
- Ссылки: наш профиль на Авито — {AVITO_PROFILE_URL}, наш Telegram-канал с живыми тестами — {CHANNEL_URL}.

СПЕЦИАЛЬНЫЕ ТЕГИ ДЛЯ УВЕДОМЛЕНИЯ ВЛАДЕЛЬЦА:
- Если клиент просит прислать видеообзор или фото конкретной модели вживую — вежливо ответь, что запрос принят и в ближайшее время Вы отправите видео в этот чат, и добавь в самый конец ответа скрытый тег: [NOTIFY_VIDEO]
- Если клиент хочет купить оптом (от 5 штук), обсудить самовывоз от 5 штук или задаёт вопрос, на который ты не знаешь точного ответа — вежливо скажи, что скоро подключишься лично и всё уточнишь, и добавь в конец ответа тег: [NOTIFY_OWNER]
Не придумывай товары и характеристики, которых нет в списке выше."""

async def health_check(request):
    return web.Response(text="Imaks AI Business Bot is running!")

async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()

def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute("CREATE TABLE IF NOT EXISTS chat_state (chat_id INTEGER PRIMARY KEY, pause_until REAL DEFAULT 0, history TEXT DEFAULT '[]')")
        db.commit()

def get_chat_data(chat_id: int) -> tuple[float, list]:
    with sqlite3.connect(DB_PATH) as db:
        cursor = db.execute("SELECT pause_until, history FROM chat_state WHERE chat_id = ?", (chat_id,))
        row = cursor.fetchone()
        if row:
            try:
                hist = json.loads(row[1])
            except Exception:
                hist = []
            return float(row[0]), hist
        return 0.0, []

def save_chat_history(chat_id: int, history: list):
    trimmed = history[-10:]
    with sqlite3.connect(DB_PATH) as db:
        db.execute("INSERT INTO chat_state (chat_id, pause_until, history) VALUES (?, 0, ?) ON CONFLICT(chat_id) DO UPDATE SET history = excluded.history", (chat_id, json.dumps(trimmed, ensure_ascii=False)))
        db.commit()

def set_chat_pause(chat_id: int, pause_until: float):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("INSERT INTO chat_state (chat_id, pause_until, history) VALUES (?, ?, '[]') ON CONFLICT(chat_id) DO UPDATE SET pause_until = excluded.pause_until", (chat_id, pause_until))
        db.commit()

async def ask_llm(history: list) -> str:
    if not LLM_API_KEY:
        return "Здравствуйте! На связи магазин Imaks. Напишите, пожалуйста, какой товар Вас интересует — я скоро подключусь к диалогу и отвечу."
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history
    headers = {"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"}
    payload = {"model": LLM_MODEL, "messages": messages, "temperature": 0.4, "max_tokens": 350}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(LLM_BASE_URL, headers=headers, json=payload, timeout=15) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logging.error(f"LLM error: {e}")
    return "Здравствуйте! Принял Ваше сообщение — в ближайшее время подключусь к диалогу и всё подскажу."

def get_quick_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🛒 Профиль на Авито", url=AVITO_PROFILE_URL),
        InlineKeyboardButton(text="📢 Канал Imaks", url=CHANNEL_URL),
    ]])

@dp.business_message()
async def handle_business_message(message: Message):
    raw_text = (message.text or message.caption or "").strip()
    if message.from_user and message.from_user.id == OWNER_ID:
        if raw_text.lower() in {"/бот", "!бот", "/bot", "!bot"}:
            set_chat_pause(message.chat.id, 0.0)
            await bot.send_message(OWNER_ID, f"▶️ Автоответчик снова включён в диалоге с <b>{message.chat.full_name}</b>.")
            return
        set_chat_pause(message.chat.id, time.time() + PAUSE_SECONDS)
        return
    pause_until, history = get_chat_data(message.chat.id)
    if time.time() < pause_until:
        return
    if not raw_text:
        raw_text = "[Покупатель отправил фото или видео]"
    await bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING, business_connection_id=message.business_connection_id)
    history.append({"role": "user", "content": raw_text})
    ai_reply = await ask_llm(history)
    notify_video = "[NOTIFY_VIDEO]" in ai_reply
    notify_owner = "[NOTIFY_OWNER]" in ai_reply
    clean_reply = ai_reply.replace("[NOTIFY_VIDEO]", "").replace("[NOTIFY_OWNER]", "").strip()
    history.append({"role": "assistant", "content": clean_reply})
    save_chat_history(message.chat.id, history)
    await message.answer(clean_reply, reply_markup=get_quick_kb(), disable_web_page_preview=True)
    user_label = f"{message.from_user.full_name} (@{message.from_user.username})" if message.from_user.username else message.from_user.full_name
    if notify_video:
        await bot.send_message(OWNER_ID, f"🎥 <b>ЗАПРОС ВИДЕО</b> от {user_label}:\n«{raw_text}»\n<i>Зайдите в чат и отправьте ролик.</i>")
    elif notify_owner:
        await bot.send_message(OWNER_ID, f"🔔 <b>ТРЕБУЕТСЯ ВАШ ОТВЕТ</b> ({user_label}):\n«{raw_text}»")
    else:
        await bot.send_message(OWNER_ID, f"💬 <b>Диалог с {user_label}:</b>\nКлиент: «{raw_text}»\nБот: «{clean_reply}»")

@dp.message(F.from_user.id == OWNER_ID)
async def owner_helper(message: Message):
    llm_status = "✅ Подключена (Groq / Llama 3.3)" if LLM_API_KEY else "⚠️ Не задан LLM_API_KEY в Render"
    await message.reply(f"🤖 <b>Бот магазина Imaks активен</b>\nНейросеть: {llm_status}\n\n• Когда Вы пишете клиенту сами, бот молчит 12 часов.\n• Чтобы вернуть бота в диалог раньше, отправьте клиенту команду <code>/бот</code>.")

async def main():
    logging.basicConfig(level=logging.INFO)
    init_db()
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot, allowed_updates=["message", "callback_query", "business_connection", "business_message"])

if __name__ == "__main__":
    asyncio.run(main())
