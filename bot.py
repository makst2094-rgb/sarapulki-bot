import asyncio
import logging
import os
import re
from pathlib import Path
from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", 0))

if not BOT_TOKEN or not OWNER_ID:
    raise ValueError("Не заданы переменные окружения BOT_TOKEN или OWNER_ID!")

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

user_langs: dict[int, str] = {}
photo_cache: dict[str, str] = {}

BASE_DIR = Path(__file__).resolve().parent

def get_lang(user_id: int) -> str:
    return user_langs.get(user_id, "en")

def find_image_path(key: str) -> Path | None:
    """Ищет картинку по имени key во всех папках проекта с любым расширением и регистром."""
    allowed_exts = {".png", ".jpg", ".jpeg", ".webp"}
    target = key.lower()
    for file in BASE_DIR.rglob("*"):
        if file.is_file() and file.suffix.lower() in allowed_exts:
            if file.stem.lower() == target or target in file.stem.lower():
                return file
    return None

def get_photo_source(key: str):
    if key in photo_cache:
        return photo_cache[key]
    path = find_image_path(key)
    if path:
        return FSInputFile(path)
    return None

TEXTS = {
    "en": {
        "welcome": (
            "<b>NEXUS — DIGITAL STORE</b>\n"
            "<code>────────────────────────</code>\n"
            "Direct access to AI tools &amp; keys.\n"
            "Payment: <b>Crypto only</b>\n\n"
            "Select a product below:"
        ),
        "switch_lang_btn": "RU / EN",
        "buy_btn": "▸ Buy Now",
        "back_btn": "◂ Back",
        "cancel_btn": "✕ Cancel Order",
        "yes_btn": "✓ Confirm",
        "no_btn": "✕ Cancel",
        "ask_qty": (
            "{title}\n"
            "<code>────────────────────────</code>\n"
            "Enter the desired quantity (number):"
        ),
        "invalid_qty": "✕ Please enter a valid number (e.g. <code>5</code> or <code>10</code>).",
        "confirm_order": (
            "<b>ORDER SUMMARY</b>\n"
            "<code>────────────────────────</code>\n"
            "▪ <b>Product:</b> {title}\n"
            "▪ <b>Quantity:</b> {qty} pcs\n"
            "▪ <b>Unit price:</b> ${unit_price}\n"
            "▪ <b>Total:</b> <b>${total_price}</b>\n\n"
            "Confirm your order?"
        ),
        "session_expired": "Session expired. Please start again.",
        "order_created": (
            "<b>ORDER CREATED</b>\n"
            "<code>────────────────────────</code>\n"
            "▪ <b>Product:</b> {title}\n"
            "▪ <b>Quantity:</b> {qty} pcs\n"
            "▪ <b>Total:</b> <b>${total_price}</b>\n\n"
            "Please wait. The manager is preparing a wallet address for your payment and will send it here shortly."
        ),
        "wallet_header": (
            "<b>PAYMENT DETAILS</b>\n"
            "<code>────────────────────────</code>"
        ),
        "wallet_footer": "Send your transaction hash (<b>TXID</b>) or a payment screenshot directly to this chat after transfer.",
        "hash_received": (
            "<b>PAYMENT SUBMITTED</b>\n"
            "<code>────────────────────────</code>\n"
            "Your transaction is being verified.\n"
            "The product will be delivered right here shortly."
        ),
    },
    "ru": {
        "welcome": (
            "<b>NEXUS — DIGITAL STORE</b>\n"
            "<code>────────────────────────</code>\n"
            "Прямой доступ к ИИ-инструментам и ключам.\n"
            "Оплата: <b>Только криптовалюта</b>\n\n"
            "Выберите позицию ниже:"
        ),
        "switch_lang_btn": "EN / RU",
        "buy_btn": "▸ Купить",
        "back_btn": "◂ Назад",
        "cancel_btn": "✕ Отменить заказ",
        "yes_btn": "✓ Подтвердить",
        "no_btn": "✕ Отмена",
        "ask_qty": (
            "{title}\n"
            "<code>────────────────────────</code>\n"
            "Введите нужное количество (числом):"
        ),
        "invalid_qty": "✕ Введите корректное число (например: <code>5</code> или <code>10</code>).",
        "confirm_order": (
            "<b>ДЕТАЛИ ЗАКАЗА</b>\n"
            "<code>────────────────────────</code>\n"
            "▪ <b>Товар:</b> {title}\n"
            "▪ <b>Количество:</b> {qty} шт.\n"
            "▪ <b>Цена за шт.:</b> ${unit_price}\n"
            "▪ <b>Итого:</b> <b>${total_price}</b>\n\n"
            "Подтвердить оформление заказа?"
        ),
        "session_expired": "Сессия истекла. Начните заново.",
        "order_created": (
            "<b>ЗАКАЗ СОЗДАН</b>\n"
            "<code>────────────────────────</code>\n"
            "▪ <b>Товар:</b> {title}\n"
            "▪ <b>Количество:</b> {qty} шт.\n"
            "▪ <b>Итого:</b> <b>${total_price}</b>\n\n"
            "Ожидайте — менеджер уже готовит адрес кошелька для оплаты и отправит его в этот чат."
        ),
        "wallet_header": (
            "<b>РЕКВИЗИТЫ ДЛЯ ОПЛАТЫ</b>\n"
            "<code>────────────────────────</code>"
        ),
        "wallet_footer": "Отправьте хэш транзакции (<b>TXID</b>) или скриншот перевода прямо в этот чат.",
        "hash_received": (
            "<b>ДАННЫЕ ПОЛУЧЕНЫ</b>\n"
            "<code>────────────────────────</code>\n"
            "Транзакция отправлена на проверку.\n"
            "Товар придёт прямо в этот чат сразу после подтверждения."
        ),
    },
}

PRODUCTS = {
    "gpt_plus": {
        "btn": {"en": "01  ChatGPT Plus", "ru": "01  ChatGPT Plus"},
        "title": "<b>ChatGPT Plus</b>",
        "desc": {
            "en": (
                "<b>CHATGPT PLUS</b>\n"
                "<code>────────────────────────</code>\n"
                "▪ <b>Format:</b> Ready account (1 month)\n"
                "▪ <b>Payment:</b> Crypto only\n\n"
                "<b>PRICING TIERS</b>\n"
                "• 1–9 units — <b>$8.00</b> / unit\n"
                "• 10–24 units — <b>$6.00</b> / unit\n"
                "• 25+ units — <b>$4.00</b> / unit"
            ),
            "ru": (
                "<b>CHATGPT PLUS</b>\n"
                "<code>────────────────────────</code>\n"
                "▪ <b>Формат:</b> Готовый аккаунт (1 месяц)\n"
                "▪ <b>Оплата:</b> Только криптовалюта\n\n"
                "<b>ПРАЙС-ЛИСТ</b>\n"
                "• 1–9 шт. — <b>$8.00</b> / шт.\n"
                "• 10–24 шт. — <b>$6.00</b> / шт.\n"
                "• 25+ шт. — <b>$4.00</b> / шт."
            ),
        },
    },
    "codex_cdk": {
        "btn": {"en": "02  Codex Phone Verification CDK", "ru": "02  Codex Phone Verification CDK"},
        "title": "<b>Codex Phone Verification CDK</b>",
        "desc": {
            "en": (
                "<b>CODEX PHONE VERIFICATION CDK</b>\n"
                "<code>────────────────────────</code>\n"
                "▪ <b>Format:</b> Phone verification &amp; Codex key\n"
                "▪ <b>Payment:</b> Crypto only\n\n"
                "<b>PRICING TIERS</b>\n"
                "• 1–9 units — <b>$2.00</b> / unit\n"
                "• 10+ units — <b>$1.50</b> / unit"
            ),
            "ru": (
                "<b>CODEX PHONE VERIFICATION CDK</b>\n"
                "<code>────────────────────────</code>\n"
                "▪ <b>Формат:</b> Ключ верификации и активации Codex\n"
                "▪ <b>Оплата:</b> Только криптовалюта\n\n"
                "<b>ПРАЙС-ЛИСТ</b>\n"
                "• 1–9 шт. — <b>$2.00</b> / шт.\n"
                "• 10+ шт. — <b>$1.50</b> / шт."
            ),
        },
    },
    "prompt": {
        "btn": {"en": "03  Limit-Bypass Prompt", "ru": "03  Limit-Bypass Prompt"},
        "title": "<b>Unique Limit-Bypass Prompt</b>",
        "desc": {
            "en": (
                "<b>UNIQUE LIMIT-BYPASS PROMPT</b>\n"
                "<code>────────────────────────</code>\n"
                "▪ <b>Format:</b> Exclusive prompt for unlimited usage\n"
                "▪ <b>Price:</b> <b>$2.00</b> / unit\n"
                "▪ <b>Payment:</b> Crypto only"
            ),
            "ru": (
                "<b>UNIQUE LIMIT-BYPASS PROMPT</b>\n"
                "<code>────────────────────────</code>\n"
                "▪ <b>Формат:</b> Уникальный промпт для обхода лимитов\n"
                "▪ <b>Цена:</b> <b>$2.00</b> / шт.\n"
                "▪ <b>Оплата:</b> Только криптовалюта"
            ),
        },
    },
}

def calculate_price(prod_key: str, qty: int) -> tuple[float, float]:
    if prod_key == "gpt_plus":
        if qty >= 25:
            unit = 4.0
        elif qty >= 10:
            unit = 6.0
        else:
            unit = 8.0
    elif prod_key == "codex_cdk":
        unit = 1.5 if qty >= 10 else 2.0
    else:
        unit = 2.0
    return unit, round(unit * qty, 2)

def fmt_price(val: float) -> str:
    return f"{val:g}" if val == int(val) else f"{val:.2f}"

class OrderState(StatesGroup):
    waiting_for_qty = State()
    waiting_for_wallet = State()
    waiting_for_hash = State()

def main_menu_kb(lang: str) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text=item["btn"][lang], callback_data=f"prod:{key}")]
        for key, item in PRODUCTS.items()
    ]
    next_lang = "ru" if lang == "en" else "en"
    buttons.append(
        [InlineKeyboardButton(text=TEXTS[lang]["switch_lang_btn"], callback_data=f"set_lang:{next_lang}")]
    )
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def product_kb(prod_key: str, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=TEXTS[lang]["buy_btn"], callback_data=f"buy:{prod_key}")],
            [InlineKeyboardButton(text=TEXTS[lang]["back_btn"], callback_data="back_main")],
        ]
    )

def confirm_kb(prod_key: str, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=TEXTS[lang]["yes_btn"], callback_data="confirm_yes"),
                InlineKeyboardButton(text=TEXTS[lang]["no_btn"], callback_data=f"prod:{prod_key}"),
            ]
        ]
    )

async def send_screen(target: types.Message | types.CallbackQuery, image_key: str, text: str, reply_markup: InlineKeyboardMarkup):
    photo = get_photo_source(image_key)

    if isinstance(target, types.Message):
        if photo:
            try:
                sent = await target.answer_photo(photo=photo, caption=text, reply_markup=reply_markup)
                if sent.photo and image_key not in photo_cache:
                    photo_cache[image_key] = sent.photo[-1].file_id
                return
            except Exception as e:
                logging.error(f"Ошибка отправки фото {image_key}: {e}")
        await target.answer(text=text, reply_markup=reply_markup)
        return

    msg = target.message
    if photo:
        try:
            if msg.photo:
                edited = await msg.edit_media(
                    media=InputMediaPhoto(media=photo, caption=text, parse_mode=ParseMode.HTML),
                    reply_markup=reply_markup,
                )
                if edited and edited.photo and image_key not in photo_cache:
                    photo_cache[image_key] = edited.photo[-1].file_id
            else:
                await msg.delete()
                sent = await msg.answer_photo(photo=photo, caption=text, reply_markup=reply_markup)
                if sent.photo and image_key not in photo_cache:
                    photo_cache[image_key] = sent.photo[-1].file_id
            return
        except Exception as e:
            logging.error(f"Ошибка смены фото {image_key}: {e}")

    if msg.photo:
        await msg.delete()
        await msg.answer(text=text, reply_markup=reply_markup)
    else:
        await msg.edit_text(text=text, reply_markup=reply_markup)

async def edit_screen_text(callback: types.CallbackQuery, text: str, reply_markup: InlineKeyboardMarkup):
    if callback.message.photo:
        await callback.message.edit_caption(caption=text, reply_markup=reply_markup)
    else:
        await callback.message.edit_text(text=text, reply_markup=reply_markup)

@dp.message(Command("debug"))
async def cmd_debug(message: types.Message):
    all_files = [str(p.relative_to(BASE_DIR)) for p in BASE_DIR.rglob("*") if p.is_file() and ".git" not in p.parts]
    await message.answer(
        f"🆔 Твой ID: <code>{message.from_user.id}</code>\n"
        f"👑 OWNER_ID в Render: <code>{OWNER_ID}</code>\n"
        f"📂 Файлы на сервере:\n<code>" + "\n".join(all_files) + "</code>"
    )

@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    lang = get_lang(message.from_user.id)
    if message.from_user.id == OWNER_ID:
        found = [k for k in ("welcome", "gpt_plus", "codex_cdk", "prompt") if find_image_path(k)]
        await message.answer(
            "<b>ADMIN MODE ACTIVE</b>\n"
            f"▪ <b>Баннеры найдены:</b> {len(found)} из 4 ({', '.join(found) or 'нет'})\n\n"
            "1. Клиент подтверждает заказ → приходит заявка.\n"
            "2. Делаешь <b>Reply</b> на заявку и кидаешь кошелёк.\n"
            "3. Клиент кидает хэш → делаешь <b>Reply</b> и отправляешь товар."
        )
    await send_screen(message, "welcome", TEXTS[lang]["welcome"], main_menu_kb(lang))

@dp.callback_query(F.data.startswith("set_lang:"))
async def switch_language(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    new_lang = callback.data.split(":")[1]
    user_langs[callback.from_user.id] = new_lang
    await edit_screen_text(callback, TEXTS[new_lang]["welcome"], main_menu_kb(new_lang))
    await callback.answer()

@dp.callback_query(F.data == "back_main")
async def back_to_main(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    lang = get_lang(callback.from_user.id)
    await send_screen(callback, "welcome", TEXTS[lang]["welcome"], main_menu_kb(lang))
    await callback.answer()

@dp.callback_query(F.data.startswith("prod:"))
async def show_product(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    lang = get_lang(callback.from_user.id)
    prod_key = callback.data.split(":")[1]
    product = PRODUCTS[prod_key]
    await send_screen(callback, prod_key, product["desc"][lang], product_kb(prod_key, lang))
    await callback.answer()

@dp.callback_query(F.data.startswith("buy:"))
async def ask_quantity(callback: types.CallbackQuery, state: FSMContext):
    lang = get_lang(callback.from_user.id)
    prod_key = callback.data.split(":")[1]
    product = PRODUCTS[prod_key]

    await state.set_state(OrderState.waiting_for_qty)
    await state.update_data(prod_key=prod_key)

    back_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=TEXTS[lang]["back_btn"], callback_data=f"prod:{prod_key}")]]
    )

    await edit_screen_text(
        callback,
        TEXTS[lang]["ask_qty"].format(title=product["title"]),
        back_kb,
    )
    await callback.answer()

@dp.message(OrderState.waiting_for_qty)
async def process_quantity(message: types.Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    data = await state.get_data()
    prod_key = data.get("prod_key")
    product = PRODUCTS[prod_key]

    if not message.text or not message.text.strip().isdigit() or int(message.text.strip()) < 1:
        await message.answer(TEXTS[lang]["invalid_qty"])
        return

    qty = int(message.text.strip())
    unit_price, total_price = calculate_price(prod_key, qty)
    await state.update_data(qty=qty, unit_price=unit_price, total_price=total_price)

    text = TEXTS[lang]["confirm_order"].format(
        title=product["title"],
        qty=qty,
        unit_price=fmt_price(unit_price),
        total_price=fmt_price(total_price),
    )
    await message.answer(text, reply_markup=confirm_kb(prod_key, lang))

@dp.callback_query(F.data == "confirm_yes")
async def order_confirmed(callback: types.CallbackQuery, state: FSMContext):
    lang = get_lang(callback.from_user.id)
    data = await state.get_data()
    prod_key = data.get("prod_key")
    qty = data.get("qty")
    unit_price = data.get("unit_price")
    total_price = data.get("total_price")

    if not prod_key or not qty:
        await callback.answer(TEXTS[lang]["session_expired"], show_alert=True)
        return

    product = PRODUCTS[prod_key]
    user = callback.from_user
    username = f"@{user.username}" if user.username else "No username"

    await state.set_state(OrderState.waiting_for_wallet)

    cancel_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=TEXTS[lang]["cancel_btn"], callback_data="back_main")]]
    )
    await edit_screen_text(
        callback,
        TEXTS[lang]["order_created"].format(
            title=product["title"],
            qty=qty,
            total_price=fmt_price(total_price),
        ),
        cancel_kb,
    )

    admin_msg = (
        "<b>NEW ORDER — STEP 1: SEND WALLET</b>\n"
        "<code>────────────────────────</code>\n"
        f"▪ <b>Client:</b> {user.full_name} ({username})\n"
        f"▪ <b>User ID:</b> <code>{user.id}</code>\n"
        f"▪ <b>Language:</b> {lang.upper()}\n"
        f"▪ <b>Product:</b> {product['title']}\n"
        f"▪ <b>Quantity:</b> {qty} pcs (${fmt_price(unit_price)} / unit)\n"
        f"▪ <b>Total:</b> <b>${fmt_price(total_price)}</b>\n\n"
        "<i>Сделай Reply на это сообщение и отправь кошелёк:</i>"
    )
    await bot.send_message(chat_id=OWNER_ID, text=admin_msg)
    await callback.answer()

@dp.message(OrderState.waiting_for_hash)
async def receive_payment_proof(message: types.Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    data = await state.get_data()
    prod_key = data.get("prod_key")
    qty = data.get("qty", "?")
    total_price = data.get("total_price", 0)
    product = PRODUCTS.get(prod_key)

    user = message.from_user
    username = f"@{user.username}" if user.username else "No username"
    prod_title = product["title"] if product else "Unknown"

    admin_header = (
        "<b>HASH RECEIVED — STEP 2: SEND PRODUCT</b>\n"
        "<code>────────────────────────</code>\n"
        f"▪ <b>Client:</b> {user.full_name} ({username})\n"
        f"▪ <b>User ID:</b> <code>{user.id}</code>\n"
        f"▪ <b>Language:</b> {lang.upper()}\n"
        f"▪ <b>Product:</b> {prod_title}\n"
        f"▪ <b>Quantity:</b> {qty} pcs\n"
        f"▪ <b>Total:</b> <b>${fmt_price(total_price)}</b>\n\n"
        "<i>Сделай Reply на ЭТО сообщение и отправь товар/файл:</i>"
    )

    await bot.send_message(chat_id=OWNER_ID, text=admin_header)
    await message.forward(chat_id=OWNER_ID)

    await message.answer(TEXTS[lang]["hash_received"])
    await state.clear()

@dp.message(F.from_user.id == OWNER_ID, F.reply_to_message)
async def admin_reply_handler(message: types.Message):
    replied_text = message.reply_to_message.text or message.reply_to_message.caption or ""
    match = re.search(r"User ID:\s*(\d+)", replied_text)

    if not match:
        await message.answer(
            "✕ Не найден <code>User ID</code>. Делай Reply именно на карточку от бота со строкой <code>User ID: ...</code>."
        )
        return

    client_id = int(match.group(1))
    client_lang = get_lang(client_id)
    client_state = FSMContext(
        storage=storage,
        key=StorageKey(bot_id=bot.id, chat_id=client_id, user_id=client_id),
    )

    try:
        if "STEP 1: SEND WALLET" in replied_text:
            await bot.send_message(
                chat_id=client_id,
                text=TEXTS[client_lang]["wallet_header"],
            )
            await message.copy_to(chat_id=client_id)
            await bot.send_message(
                chat_id=client_id,
                text=TEXTS[client_lang]["wallet_footer"],
            )
            await client_state.set_state(OrderState.waiting_for_hash)
            await message.answer(f"✓ Кошелёк отправлен клиенту (ID: <code>{client_id}</code>). Ожидаем хэш.")
        else:
            await message.copy_to(chat_id=client_id)
            await client_state.clear()
            await message.answer(f"✓ Товар успешно доставлен клиенту (ID: <code>{client_id}</code>).")

    except Exception as e:
        await message.answer(f"✕ Ошибка при отправке клиенту: <code>{e}</code>")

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
