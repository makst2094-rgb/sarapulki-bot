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
        "title": "🤖 <b>ChatGPT Plus</b>",
        "min_qty": 1,
        "desc": (
            "🤖 <b>ChatGPT Plus</b>\n\n"
            "🔑 <b>Format:</b> Ready-to-use account (1 month)\n"
            "💰 <b>Pricing:</b>\n"
            "• 1–9 units: <b>$6</b> each\n"
            "• 10–24 units: <b>$5</b> each\n"
            "• 25+ units: <b>$4</b> each\n\n"
            "🪙 <b>Payment:</b> Crypto payments only"
        ),
    },
    "codex_cdk": {
        "btn": "2. Codex Phone Verification CDK",
        "title": "🤖 <b>Codex Phone Verification CDK</b>",
        "min_qty": 1,
        "desc": (
            "🤖 <b>Codex Phone Verification CDK</b>\n\n"
            "🔑 <b>Format:</b> Phone verification &amp; Codex activation key\n"
            "💰 <b>Pricing:</b>\n"
            "• 1–9 units: <b>$2</b> each\n"
            "• 10+ units: <b>$1.50</b> each\n\n"
            "🪙 <b>Payment:</b> Crypto payments only"
        ),
    },
    "gpt_business": {
        "btn": "3. ChatGPT Business",
        "title": "🤖 <b>ChatGPT Business Team NW (5 Slots)</b>",
        "min_qty": 5,
        "desc": (
            "🤖 <b>ChatGPT Business Team NW (5 Slots)</b>\n\n"
            "🔑 <b>Format:</b> Team workspace (5 slots)\n"
            "💰 <b>Price:</b> <b>$5.00</b> each\n"
            "📦 <b>Minimum order:</b> 5 units\n\n"
            "🪙 <b>Payment:</b> Crypto payments only"
        ),
    },
    "prompt": {
        "btn": "4. Prompt",
        "title": "🧠 <b>Unique ChatGPT Limit-Bypass Prompt</b>",
        "min_qty": 1,
        "desc": (
            "🧠 <b>Unique ChatGPT Limit-Bypass Prompt</b>\n\n"
            "🔑 <b>Format:</b> Exclusive prompt that lets you use ChatGPT without spending message limits\n"
            "💰 <b>Price:</b> <b>$2</b> each\n\n"
            "🪙 <b>Payment:</b> Crypto payments only"
        ),
    },
}

def calculate_price(prod_key: str, qty: int) -> tuple[float, float]:
    """Возвращает (цена_за_штуку, итоговая_сумма)"""
    if prod_key == "gpt_plus":
        if qty >= 25:
            unit = 4.0
        elif qty >= 10:
            unit = 5.0
        else:
            unit = 6.0
    elif prod_key == "codex_cdk":
        unit = 1.5 if qty >= 10 else 2.0
    elif prod_key == "gpt_business":
        unit = 5.0
    else:
        unit = 2.0
    return unit, round(unit * qty, 2)

def fmt_price(val: float) -> str:
    return f"{val:g}" if val == int(val) else f"{val:.2f}"

class OrderState(StatesGroup):
    waiting_for_qty = State()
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
                InlineKeyboardButton(text="🟢 Yes", callback_data="confirm_yes"),
                InlineKeyboardButton(text="🔴 No", callback_data=f"prod:{prod_key}"),
            ]
        ]
    )

WELCOME_TEXT = (
    "👋 <b>Hello!</b>\n\n"
    "Welcome to our digital goods store. Crypto payments only.\n\n"
    "🛍 <b>What are you looking for?</b> Choose from the buttons below:"
)

@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    if message.from_user.id == OWNER_ID:
        await message.answer(
            "👑 <b>Admin Mode Active</b>\n\n"
            "1️⃣ Когда клиент выберет количество и нажмёт <b>Yes</b>, тебе придёт заявка.\n"
            "2️⃣ Сделай <b>Reply</b> на заявку и скинь адрес кошелька — бот сам попросит у клиента хэш.\n"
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

# --- ЗАПРОС КОЛИЧЕСТВА ПОСЛЕ НАЖАТИЯ BUY NOW ---
@dp.callback_query(F.data.startswith("buy:"))
async def ask_quantity(callback: types.CallbackQuery, state: FSMContext):
    prod_key = callback.data.split(":")[1]
    product = PRODUCTS[prod_key]

    await state.set_state(OrderState.waiting_for_qty)
    await state.update_data(prod_key=prod_key)

    min_note = f"\n⚠️ <b>Minimum order:</b> {product['min_qty']} units" if product["min_qty"] > 1 else ""
    back_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Back", callback_data=f"prod:{prod_key}")]]
    )

    await callback.message.edit_text(
        f"{product['title']}\n\n"
        f"🔢 <b>How many units do you want to buy?</b>\n"
        f"Please send a number in this chat.{min_note}",
        reply_markup=back_kb,
    )
    await callback.answer()

# --- ПРОВЕРКА КОЛИЧЕСТВА И ПОКАЗ ПОДТВЕРЖДЕНИЯ ---
@dp.message(OrderState.waiting_for_qty)
async def process_quantity(message: types.Message, state: FSMContext):
    data = await state.get_data()
    prod_key = data.get("prod_key")
    product = PRODUCTS[prod_key]

    if not message.text or not message.text.strip().isdigit():
        await message.answer("❌ Please enter a valid number (e.g. <code>5</code> or <code>10</code>).")
        return

    qty = int(message.text.strip())
    min_qty = product["min_qty"]

    if qty < min_qty:
        await message.answer(f"⚠️ Minimum order for {product['title']} is <b>{min_qty} units</b>. Please enter {min_qty} or more:")
        return

    unit_price, total_price = calculate_price(prod_key, qty)
    await state.update_data(qty=qty, unit_price=unit_price, total_price=total_price)

    text = (
        "⚠️ <b>Order Confirmation</b>\n\n"
        f"📦 <b>Product:</b> {product['title']}\n"
        f"🔢 <b>Quantity:</b> {qty} units\n"
        f"💵 <b>Unit price:</b> ${fmt_price(unit_price)}\n"
        f"💰 <b>Total to pay:</b> <b>${fmt_price(total_price)}</b>\n\n"
        "Are you sure you want to confirm this order?"
    )
    await message.answer(text, reply_markup=confirm_kb(prod_key))

# --- 1. КЛИЕНТ ПОДТВЕРДИЛ ЗАКАЗ (YES) ---
@dp.callback_query(F.data == "confirm_yes")
async def order_confirmed(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    prod_key = data.get("prod_key")
    qty = data.get("qty")
    unit_price = data.get("unit_price")
    total_price = data.get("total_price")

    if not prod_key or not qty:
        await callback.answer("Session expired, please start again.", show_alert=True)
        return

    product = PRODUCTS[prod_key]
    user = callback.from_user
    username = f"@{user.username}" if user.username else "No username"

    await state.set_state(OrderState.waiting_for_wallet)

    cancel_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Cancel Order", callback_data="back_main")]]
    )
    await callback.message.edit_text(
        "⏳ <b>Order Created!</b>\n\n"
        f"📦 <b>Item:</b> {product['title']}\n"
        f"🔢 <b>Quantity:</b> {qty} units\n"
        f"💰 <b>Total:</b> <b>${fmt_price(total_price)}</b>\n\n"
        "Please wait a moment — our manager is preparing the crypto wallet address for your payment and will send it right here.",
        reply_markup=cancel_kb,
    )

    admin_msg = (
        "🆕 <b>NEW ORDER (STEP 1: SEND WALLET)</b>\n\n"
        f"👤 <b>Client:</b> {user.full_name} ({username})\n"
        f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
        f"📦 <b>Product:</b> {product['title']}\n"
        f"🔢 <b>Quantity:</b> {qty} units (${fmt_price(unit_price)} each)\n"
        f"💰 <b>Total:</b> <b>${fmt_price(total_price)}</b>\n\n"
        "👇 <i>Сделай Reply на это сообщение и отправь кошелёк для оплаты:</i>"
    )
    await bot.send_message(chat_id=OWNER_ID, text=admin_msg)
    await callback.answer()

# --- 2. КЛИЕНТ ОТПРАВЛЯЕТ ХЭШ / СКРИНШОТ ---
@dp.message(OrderState.waiting_for_hash)
async def receive_payment_proof(message: types.Message, state: FSMContext):
    data = await state.get_data()
    prod_key = data.get("prod_key")
    qty = data.get("qty", "?")
    total_price = data.get("total_price", 0)
    product = PRODUCTS.get(prod_key)

    user = message.from_user
    username = f"@{user.username}" if user.username else "No username"
    prod_title = product["title"] if product else "Unknown"

    admin_header = (
        "💸 <b>PAYMENT HASH RECEIVED (STEP 2: SEND PRODUCT)</b>\n\n"
        f"👤 <b>Client:</b> {user.full_name} ({username})\n"
        f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
        f"📦 <b>Product:</b> {prod_title}\n"
        f"🔢 <b>Quantity:</b> {qty} units\n"
        f"💰 <b>Total:</b> <b>${fmt_price(total_price)}</b>\n\n"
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
            await client_state.set_state(OrderState.waiting_for_hash)
            await message.answer(f"✅ Кошелёк отправлен клиенту (ID: <code>{client_id}</code>). Бот ждёт от него хэш!")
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
