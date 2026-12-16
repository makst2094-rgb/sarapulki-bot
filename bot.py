import asyncio
import logging
import os
import re
from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", 0))

if not BOT_TOKEN or not OWNER_ID:
    raise ValueError("Не заданы переменные окружения BOT_TOKEN или OWNER_ID!")

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

PRODUCTS = {
    "gpt_plus": {
        "btn": "1. ChatGPT Plus",
        "title": "⚡️ <b>ChatGPT Plus</b>",
        "price": "8",
        "desc": (
            "⚡️ <b>ChatGPT Plus</b>\n\n"
            "🔑 <b>Format:</b> Ready-to-use account\n"
            "⏳ <b>Duration:</b> 1 month subscription\n"
            "💰 <b>Price:</b> $8\n"
            "🪙 <b>Payment:</b> Crypto only\n"
            "📦 <b>Delivery:</b> Instant delivery to this chat after payment"
        ),
    },
    "codex_cdk": {
        "btn": "2. Codex Phone Verification CDK",
        "title": "📱 <b>Codex Phone Verification CDK</b>",
        "price": "2",
        "desc": (
            "📱 <b>Codex Phone Verification CDK</b>\n\n"
            "🔑 <b>Format:</b> CDK key for phone verification &amp; Codex activation\n"
            "💰 <b>Price:</b> $2\n"
            "🪙 <b>Payment:</b> Crypto only\n"
            "📦 <b>Delivery:</b> Instant delivery to this chat after payment"
        ),
    },
    "gpt_business": {
        "btn": "3. ChatGPT Business",
        "title": "🛒 <b>ChatGPT Business Team NW (5 Slots)</b>",
        "price": "4.15",
        "desc": (
            "🛒 <b>ChatGPT Business Team NW (5 Slots)</b>\n\n"
            "🔑 <b>Format:</b> Team workspace (5 slots)\n"
            "💰 <b>Price:</b> $4.15\n"
            "🪙 <b>Payment:</b> Crypto only\n"
            "📦 <b>Delivery:</b> Instant delivery to this chat after payment"
        ),
    },
    "prompt": {
        "btn": "4. Prompt",
        "title": "🧠 <b>Unique ChatGPT Limit-Bypass Prompt</b>",
        "price": "2",
        "desc": (
            "🧠 <b>Unique ChatGPT Limit-Bypass Prompt</b>\n\n"
            "🔑 <b>Format:</b> Exclusive prompt that lets you use ChatGPT without spending message limits\n"
            "💰 <b>Price:</b> $2\n"
            "🪙 <b>Payment:</b> Crypto only\n"
            "📦 <b>Delivery:</b> Instant delivery to this chat after payment"
        ),
    },
}

class OrderState(StatesGroup):
    waiting_for_wallet = State()
    waiting_for_hash = State()

def main_menu_kb() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text=item["btn"], callback_data=f"prod:{key}")]
        for key, item in PRODUCTS.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def product_kb(prod_key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🛒 Buy Now", callback_data=f"buy:{prod_key}")],
            [InlineKeyboardButton(text="🔙 Back", callback_data="back_main")],
        ]
    )

def confirm_kb(prod_key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🟢 Yes", callback_data=f"confirm_yes:{prod_key}"),
                InlineKeyboardButton(text="🔴 No", callback_data=f"prod:{prod_key}"),
            ]
        ]
    )

WELCOME_TEXT = (
    "👋 <b>Hello!</b>\n\n"
    "Welcome to our digital goods store with instant auto-delivery. "
    "Pay directly from your wallet — your order will arrive right here in this chat within seconds.\n\n"
    "🛍 <b>What are you looking for?</b> Choose from the buttons below:"
)

@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    if message.from_user.id == OWNER_ID:
        await message.answer(
            "👑 <b>Admin Mode Active</b>\n\n"
            "1️⃣ Когда клиент нажмёт <b>Yes</b>, тебе придёт заявка.\n"
            "2️⃣ Сделай <b>Reply</b> на заявку и скинь адрес кошелька — бот сам переведёт клиента в режим отправки хэша.\n"
            "3️⃣ Когда клиент скинет хэш/скрин, сделай <b>Reply</b> на сообщение с хэшем и отправь файл/товар."
        )
    await message.answer(WELCOME_TEXT, reply_markup=main_menu_kb())

@dp.callback_query(F.data == "back_main")
async def back_to_main(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(WELCOME_TEXT, reply_markup=main_menu_kb())
    await callback.answer()

@dp.callback_query(F.data.startswith("prod:"))
async def show_product(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    prod_key = callback.data.split(":")[1]
    product = PRODUCTS[prod_key]
    await callback.message.edit_text(product["desc"], reply_markup=product_kb(prod_key))
    await callback.answer()

@dp.callback_query(F.data.startswith("buy:"))
async def confirm_purchase(callback: types.CallbackQuery):
    prod_key = callback.data.split(":")[1]
    product = PRODUCTS[prod_key]
    text = (
        "⚠️ <b>Order Confirmation</b>\n\n"
        f"Are you sure you want to purchase {product['title']} for <b>${product['price']}</b>?"
    )
    await callback.message.edit_text(text, reply_markup=confirm_kb(prod_key))
    await callback.answer()

# --- 1. КЛИЕНТ ПОДТВЕРДИЛ ЗАКАЗ (YES) ---
@dp.callback_query(F.data.startswith("confirm_yes:"))
async def order_confirmed(callback: types.CallbackQuery, state: FSMContext):
    prod_key = callback.data.split(":")[1]
    product = PRODUCTS[prod_key]
    user = callback.from_user
    username = f"@{user.username}" if user.username else "No username"

    await state.set_state(OrderState.waiting_for_wallet)
    await state.update_data(prod_key=prod_key)

    # Сообщение клиенту
    cancel_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Cancel Order", callback_data="back_main")]]
    )
    await callback.message.edit_text(
        "⏳ <b>Order Created!</b>\n\n"
        f"📦 <b>Item:</b> {product['title']}\n"
        f"💰 <b>Price:</b> ${product['price']}\n\n"
        "Please wait a moment — our manager is preparing the crypto wallet address for your payment and will send it right here.",
        reply_markup=cancel_kb,
    )

    # Уведомление админу (этап 1: нужно скинуть кошелёк)
    admin_msg = (
        "🆕 <b>NEW ORDER (STEP 1: SEND WALLET)</b>\n\n"
        f"👤 <b>Client:</b> {user.full_name} ({username})\n"
        f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
        f"📦 <b>Product:</b> {product['title']}\n"
        f"💰 <b>Price:</b> ${product['price']}\n\n"
        "👇 <i>Сделай Reply на это сообщение и отправь кошелёк для оплаты:</i>"
    )
    await bot.send_message(chat_id=OWNER_ID, text=admin_msg)
    await callback.answer()

# --- 2. КЛИЕНТ ОТПРАВЛЯЕТ ХЭШ / СКРИНШОТ ---
@dp.message(OrderState.waiting_for_hash)
async def receive_payment_proof(message: types.Message, state: FSMContext):
    data = await state.get_data()
    prod_key = data.get("prod_key")
    product = PRODUCTS.get(prod_key)

    user = message.from_user
    username = f"@{user.username}" if user.username else "No username"
    prod_title = product["title"] if product else "Unknown"
    prod_price = product["price"] if product else "?"

    # Уведомление админу (этап 2: пришёл хэш, нужно выдать товар)
    admin_header = (
        "💸 <b>PAYMENT HASH RECEIVED (STEP 2: SEND PRODUCT)</b>\n\n"
        f"👤 <b>Client:</b> {user.full_name} ({username})\n"
        f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
        f"📦 <b>Product:</b> {prod_title}\n"
        f"💰 <b>Price:</b> ${prod_price}\n\n"
        "👇 <i>Сделай Reply на ЭТО сообщение и отправь файл/данные товара:</i>"
    )

    await bot.send_message(chat_id=OWNER_ID, text=admin_header)
    await message.forward(chat_id=OWNER_ID)

    await message.answer(
        "✅ <b>Thank you! Your transaction details have been received.</b>\n\n"
        "⏳ We are verifying your payment. Your product will be delivered right here in this chat shortly!"
    )
    await state.clear()

# --- 3. ОБРАБОТКА REPLY ОТ АДМИНА (И ДЛЯ КОШЕЛЬКА, И ДЛЯ ТОВАРА) ---
@dp.message(F.from_user.id == OWNER_ID, F.reply_to_message)
async def admin_reply_handler(message: types.Message):
    replied_text = message.reply_to_message.text or message.reply_to_message.caption or ""
    match = re.search(r"User ID:\s*(\d+)", replied_text)

    if not match:
        await message.answer(
            "⚠️ Не найден <code>User ID</code>. Делай Reply именно на карточку от бота, где есть строка <code>User ID: ...</code>."
        )
        return

    client_id = int(match.group(1))
    client_state = FSMContext(
        storage=storage,
        key=StorageKey(bot_id=bot.id, chat_id=client_id, user_id=client_id),
    )

    try:
        # Если это ответ на STEP 1 (отправка кошелька клиенту)
        if "STEP 1: SEND WALLET" in replied_text:
            await bot.send_message(
                chat_id=client_id,
                text="💳 <b>Payment Wallet Details:</b>",
            )
            await message.copy_to(chat_id=client_id)
            await bot.send_message(
                chat_id=client_id,
                text="📩 <b>After completing the transfer, please send your transaction hash (TXID) or a screenshot directly to this chat.</b>",
            )
            # Переводим клиента в режим ожидания хэша
            await client_state.set_state(OrderState.waiting_for_hash)
            await message.answer(f"✅ Кошелёк отправлен клиенту (ID: <code>{client_id}</code>). Бот ждёт от него хэш!")

        # Если это ответ на STEP 2 (выдача товара клиенту)
        else:
            await message.copy_to(chat_id=client_id)
            await client_state.clear()
            await message.answer(f"✅ Товар/файл успешно доставлен клиенту (ID: <code>{client_id}</code>)!")

    except Exception as e:
        await message.answer(f"❌ Ошибка при отправке клиенту: <code>{e}</code>")

# --- МИНИ-СЕРВЕР ДЛЯ RENDER WEB SERVICE ---
async def health_check(request):
    return web.Response(text="Bot is running!")

async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

async def main():
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
