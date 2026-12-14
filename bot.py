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
LLM_API_KEY = (os.getenv("LLM_API_KEY") or "").strip()
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/imaks_avito1")
AVITO_PROFILE_URL = os.getenv("AVITO_PROFILE_URL", "https://www.avito.ru")
PAUSE_SECONDS = int(os.getenv("PAUSE_SECONDS", "43200"))
DB_PATH = os.getenv("DB_PATH", "business_bot.db")
PORT = int(os.getenv("PORT", "8080"))

GROQ_MODELS = [
    os.getenv("LLM_MODEL", "openai/gpt-oss-120b"),
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
    "meta-llama/llama-4-maverick-17b-128e-instruct",
]

if not BOT_TOKEN or not OWNER_ID:
    raise ValueError("Ошибка: проверьте BOT_TOKEN и OWNER_ID / ADMIN_ID в Environment Variables на Render")

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

SYSTEM_PROMPT = (
    "Ты — вежливый, компетентный онлайн-консультант магазина товаров для ремонта, гаража, рыбалки и активного отдыха «Imaks».\n"
    "Твоя задача — вести живой, естественный диалог с покупателем в личных сообщениях Telegram и самостоятельно закрывать максимум его вопросов.\n\n"
    "ПРАВИЛА ОБЩЕНИЯ:\n"
    "1. Общайся строго на «Вы», доброжелательно, спокойно и без канцелярита.\n"
    "2. Пиши коротко и по делу (обычно 2–4 предложения). Не вываливай весь прайс-лист разом, если клиент спросил только об одном товаре.\n"
    "3. Помни контекст переписки: не здоровайся повторно, если диалог уже идёт.\n"
    "4. Пиши чистым понятным текстом без HTML-тегов.\n\n"
    "АССОРТИМЕНТ И ЦЕНЫ В НАЛИЧИИ:\n"
    "1) Подкапотный аккумуляторный COB-фонарь Work Light ZJ-8905 — 909 руб. (сейчас идёт финальная распродажа остатков партии, осталось 50 штук, новых завозов не будет; длинный корпус, ровный яркий свет под капот, в гараж или палатку, зарядка от кабеля).\n"
    "2) Магнитный светодиодный фонарь для ремонта авто — 719 руб. (удобно крепится на металлические поверхности под капотом или в гараже).\n"
    "3) Строительный прожектор 3 LED — 688 руб.\n"
    "4) Строительный прожектор LED (4 секции) — 854 руб.\n"
    "5) Светодиодный фонарь-жезл — 909 руб.\n"
    "6) Походные термосы Weiss (нержавеющая сталь, чёрный или зелёный цвет): объём 1,7 л — 2 688 руб.; объём 2,0 л — 2 944 руб.; объём 2,5 л — 3 162 руб.\n"
    "7) Аккумуляторная цепная мини-пила — 926 руб.\n"
    "8) Держатель для бит на карабине (набор 6 шт., чёрный или оранжевый) — 750 руб.\n\n"
    "УСЛОВИЯ ПРОДАЖИ, ДОСТАВКИ И ПРОВЕРКИ:\n"
    "- Доставка: отправляем от 1 штуки в любой регион России через Авито Доставку (СДЭК, Яндекс Доставка, Почта России, 5Post).\n"
    "- Проверка: перед отправкой каждый товар лично проверяется и заряжается; при получении в пункте выдачи действует официальная проверка товара от Авито.\n"
    "- Самовывоз: возможен ТОЛЬКО при заказе от 5 штук (поштучно отправляем только Авито Доставкой).\n"
    "- Опт и скидки за объём: при заказе от 5–10 штук условия и скидка обсуждаются индивидуально заранее.\n"
    f"- Ссылки: наш Telegram-канал с живыми обзорами и тестами — {CHANNEL_URL}, профиль для оформления заказа на Авито — {AVITO_PROFILE_URL}.\n\n"
    "СПЕЦИАЛЬНЫЕ КОМАНДЫ ДЛЯ ВЫЗОВА ВЛАДЕЛЬЦА (ВСТАВЛЯЙ В КОНЕЦ ОТВЕТА ТОЛЬКО ПРИ НЕОБХОДИМОСТИ):\n"
    f"- Если покупатель просит прислать видеообзор конкретной модели или показать товар вживую на видео: вежливо напиши, что запрос принят и в ближайшее время Вы отправите видео в этот чат (а также напомни, что часть обзоров уже есть в канале {CHANNEL_URL}), и обязательно добавь в самый конец сообщения тег [CALL_OWNER_VIDEO].\n"
    "- Если покупатель хочет оформить оптовый заказ (от 5 штук), обсудить индивидуальную скидку или самовывоз партии: вежливо уточни, какие модели и в каком количестве интересуют, сообщи, что владелец скоро подключится для расчёта, и добавь в самый конец тег [CALL_OWNER_OPT].\n"
    "- Если клиент задаёт сложный нестандартный вопрос, на который нет ответа в правилах выше: вежливо ответь, что уточнишь информацию и скоро вернёшься с ответом, и добавь тег [CALL_OWNER_OTHER]."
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
        db.execute("CREATE TABLE IF NOT EXISTS chat_history (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, role TEXT, content TEXT, created_at REAL)")
        db.commit()

def get_pause_until(chat_id: int) -> float:
    with sqlite3.connect(DB_PATH) as db:
        row = db.execute("SELECT pause_until FROM chat_state WHERE chat_id = ?", (chat_id,)).fetchone()
        return float(row[0]) if row else 0.0

def set_pause_until(chat_id: int, pause_until: float):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("INSERT INTO chat_state (chat_id, pause_until) VALUES (?, ?) ON CONFLICT(chat_id) DO UPDATE SET pause_until = excluded.pause_until", (chat_id, pause_until))
        db.commit()

def add_history(chat_id: int, role: str, content: str):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("INSERT INTO chat_history (chat_id, role, content, created_at) VALUES (?, ?, ?, ?)", (chat_id, role, content, time.time()))
        db.execute("DELETE FROM chat_history WHERE chat_id = ? AND id NOT IN (SELECT id FROM chat_history WHERE chat_id = ? ORDER BY id DESC LIMIT 12)", (chat_id, chat_id))
        db.commit()

def get_history(chat_id: int) -> list[dict]:
    with sqlite3.connect(DB_PATH) as db:
        rows = db.execute("SELECT role, content FROM chat_history WHERE chat_id = ? ORDER BY id ASC", (chat_id,)).fetchall()
        return [{"role": r[0], "content": r[1]} for r in rows]

def clear_history(chat_id: int):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("DELETE FROM chat_history WHERE chat_id = ?", (chat_id,))
        db.commit()

def get_links_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🛒 Профиль на Авито", url=AVITO_PROFILE_URL),
        InlineKeyboardButton(text="📢 Канал Imaks", url=CHANNEL_URL),
    ]])

async def ask_groq(messages: list[dict]) -> tuple[str | None, str | None]:
    if not LLM_API_KEY:
        return None, "Не задан LLM_API_KEY в Environment Variables на Render"
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"}
    last_error = "Неизвестная ошибка"
    async with aiohttp.ClientSession() as session:
        for model_name in GROQ_MODELS:
            payload = {
                "model": model_name,
                "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + messages,
                "temperature": 0.4,
                "max_tokens": 500,
            }
            try:
                async with session.post(url, json=payload, headers=headers, timeout=20) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return data["choices"][0]["message"]["content"].strip(), None
                    err_text = await resp.text()
                    last_error = f"HTTP {resp.status} ({model_name}): {err_text[:250]}"
                    if resp.status in (400, 404):
                        continue
                    return None, last_error
            except Exception as e:
                last_error = f"Исключение ({model_name}): {e}"
                continue
    return None, last_error

@dp.business_message()
async def handle_business_message(message: Message):
    raw_text = (message.text or message.caption or "").strip()
    if message.from_user and message.from_user.id == OWNER_ID:
        if raw_text.lower() in ("/бот", "!бот", "/bot"):
            set_pause_until(message.chat.id, 0.0)
            clear_history(message.chat.id)
            try:
                await message.delete()
            except Exception:
                pass
            await bot.send_message(OWNER_ID, f"▶️ Автоответы ИИ снова включены в диалоге с {message.chat.full_name}.")
            return
        set_pause_until(message.chat.id, time.time() + PAUSE_SECONDS)
        return

    if time.time() < get_pause_until(message.chat.id):
        return

    if not raw_text:
        raw_text = "[Покупатель отправил фото или видеофайл]"

    conn_id = message.business_connection_id
    await bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING, business_connection_id=conn_id)

    add_history(message.chat.id, "user", raw_text)
    history = get_history(message.chat.id)
    ai_reply, error = await ask_groq(history)

    if error or not ai_reply:
        logging.error(f"Groq error: {error}")
        await bot.send_message(
            OWNER_ID,
            f"⚠️ <b>Ошибка нейросети Groq:</b>\n<code>{error}</code>\n\nСообщение от {message.from_user.full_name}: «{raw_text}»"
        )
        fallback = "Здравствуйте! Принял Ваше сообщение — в ближайшее время подключусь к диалогу и всё подскажу."
        await message.answer(fallback, reply_markup=get_links_kb(), disable_web_page_preview=True)
        return

    notify_tag = None
    for tag in ("[CALL_OWNER_VIDEO]", "[CALL_OWNER_OPT]", "[CALL_OWNER_OTHER]"):
        if tag in ai_reply:
            notify_tag = tag
            ai_reply = ai_reply.replace(tag, "").strip()

    add_history(message.chat.id, "assistant", ai_reply)
    await message.answer(ai_reply, reply_markup=get_links_kb(), disable_web_page_preview=True)

    if notify_tag:
        labels = {
            "[CALL_OWNER_VIDEO]": "🎥 <b>ЗАПРОС ВИДЕООБЗОРА</b>",
            "[CALL_OWNER_OPT]": "📦 <b>ЗАПРОС НА ОПТ / САМОВЫВОЗ</b>",
            "[CALL_OWNER_OTHER]": "💬 <b>ТРЕБУЕТСЯ ВАШ ОТВЕТ</b>",
        }
        user_tag = f"@{message.from_user.username}" if message.from_user.username else "без ника"
        await bot.send_message(
            OWNER_ID,
            f"{labels[notify_tag]} от {message.from_user.full_name} ({user_tag}):\nКлиент: «{raw_text}»\nБот ответил: «{ai_reply}»"
        )

@dp.message(F.from_user.id == OWNER_ID)
async def owner_status(message: Message):
    test_reply, test_err = await ask_groq([{"role": "user", "content": "Ответь одним словом: Готов"}])
    if test_err:
        status_line = f"❌ Ошибка Groq:\n<code>{test_err}</code>"
    else:
        status_line = f"✅ Подключена и отвечает ({test_reply})"
    await message.reply(
        f"🤖 <b>Бот магазина Imaks активен</b>\n"
        f"Нейросеть: {status_line}\n\n"
        f"• Когда Вы пишете клиенту сами, бот молчит 12 часов.\n"
        f"• Чтобы вернуть бота в диалог раньше, отправьте клиенту команду <code>/бот</code>."
    )

async def main():
    logging.basicConfig(level=logging.INFO)
    init_db()
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot, allowed_updates=["message", "business_connection", "business_message"])

if __name__ == "__main__":
    asyncio.run(main())
