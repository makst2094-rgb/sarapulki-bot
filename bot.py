import asyncio
import logging
import os
import re
from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

# Настройка логирования
logging.basicConfig(level=logging.INFO)

# Получаем переменные окружения из Render
BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", 0))

if not BOT_TOKEN or not OWNER_ID:
    raise ValueError("Не заданы переменные окружения BOT_TOKEN или OWNER_ID!")

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())

# --- ТВОИ КРИПТО-КОШЕЛЬКИ (впиши свои адреса вместо заглушек) ---
WALLETS_TEXT = (
    "• <b>USDT (TRC20):</b> <code>TYourTRC20WalletAddressHere</code>\n"
    "• <b>USDT (BEP20):</b> <code>0xYourBEP20WalletAddressHere</code>\n"
    "• <b>TON:</b> <code>UQYourTONWalletAddressHere</code>"
)

# --- КАТАЛОГ ТОВАРОВ ---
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

# --- СОСТОЯНИЯ (FSM) ---
class OrderState(StatesGroup):
    waiting_for_hash = State()

# --- КЛАВИАТУРЫ ---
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

# --- ТЕКСТ ПРИВЕТСТВИЯ ---
WELCOME_TEXT = (
    "👋 <b>Hello!</b>\n\n"
    "Welcome to our digital goods store with instant auto-delivery. "
    "Pay directly from your wallet — your order will arrive right here in this chat within seconds.\n\n"
    "🛍 <b>What are you looking for?</b> Choose from the buttons below:"
)

# --- ОБРАБОТЧИКИ ---

@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    if message.from_user.id == OWNER_ID:
        await message.answer(
            "👑 <b>Admin Mode Active</b>\n\n"
            "When a customer submits a transaction hash, you will receive a notification here.\n"
            "To send the product or reply to the customer, simply <b>Reply (Ответить)</b> to the order message from the bot."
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

@dp.callback_query(F.data.startswith("confirm_yes:"))
async def start_manual_payment(callback: types.CallbackQuery, state: FSMContext):
    prod_key = callback.data.split(":")[1]
    product = PRODUCTS[prod_key]

    await state.set_state(OrderState.waiting_for_hash)
    await state.update_data(prod_key=prod_key)

    pay_text = (
        "💳 <b>Payment Details</b>\n\n"
        f"📦 <b>Item:</b> {product['title']}\n"
        f"💰 <b>Amount to pay:</b> <code>${product['price']}</code>\n\n"
        "Send the exact amount in crypto to one of the wallets below:\n\n"
        f"{WALLETS_TEXT}\n\n"
        "📩 <b>After payment, please send your transaction hash (TXID) or a payment screenshot directly to this chat.</b>"
    )
    cancel_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Cancel Order", callback_data="back_main")]]
    )
    await callback.message.edit_text(pay_text, reply_markup=cancel_kb)
    await callback.answer()

# --- ПРИЁМ ХЭША / СКРИНШОТА ОТ КЛИЕНТА ---
@dp.message(OrderState.waiting_for_hash)
async def receive_payment_proof(message: types.Message, state: FSMContext):
    data = await state.get_data()
    prod_key = data.get("prod_key")
    product = PRODUCTS.get(prod_key)

    user = message.from_user
    username = f"@{user.username}" if user.username else "No username"

    admin_header = (
        "🚨 <b>NEW ORDER / PAYMENT SUBMITTED</b>\n\n"
        f"👤 <b>Client:</b> {user.full_name} ({username})\n"
        f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
        f"📦 <b>Product:</b> {product['title']}\n"
        f"💰 <b>Price:</b> ${product['price']}\n\n"
        "👇 <i>Reply (Ответить) to THIS message to send the product/reply to the client:</i>"
    )

    # Отправляем карточку заказа админу
    await bot.send_message(chat_id=OWNER_ID, text=admin_header)
    # Пересылаем сам хэш или скриншот от клиента
    await message.forward(chat_id=OWNER_ID)

    # Отвечаем клиенту
    await message.answer(
        "✅ <b>Thank you! Your payment details have been received.</b>\n\n"
        "⏳ We are verifying your transaction. Your order will be delivered right here in this chat shortly!"
    )
    await state.clear()

# --- ОТВЕТ АДМИНА КЛИЕНТУ ЧЕРЕЗ REPLY ---
@dp.message(F.from_user.id == OWNER_ID, F.reply_to_message)
async def admin_reply_to_client(message: types.Message):
    replied_text = message.reply_to_message.text or message.reply_to_message.caption or ""
    match = re.search(r"User ID:\s*(\d+)", replied_text)

    if not match:
        await message.answer("⚠️ Не удалось найти User ID клиента. Отвечай (Reply) именно на сообщение бота со строкой <code>User ID: ...</code>.")
        return

    client_id = int(match.group(1))
    try:
        # Копируем сообщение админа (текст, файл или фото) напрямую клиенту
        await message.copy_to(chat_id=client_id)
        await message.answer(f"✅ Сообщение успешно отправлено клиенту (ID: <code>{client_id}</code>)!")
    except Exception as e:
        await message.answer(f"❌ Ошибка при отправке клиенту: <code>{e}</code>")

async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
