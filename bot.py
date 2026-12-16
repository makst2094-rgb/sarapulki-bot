import asyncio
import logging
import os
import re
from pathlib import Path
from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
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
IMAGES_DIR = BASE_DIR / "images"

def get_lang(user_id: int) -> str:
    return user_langs.get(user_id, "en")

def find_image_path(key: str) -> Path | None:
    """Ищет картинку по имени key с любым расширением (.png, .jpg, .jpeg, .webp) без учёта регистра."""
    if not IMAGES_DIR.exists():
        logging.warning(f"Папка с картинками не найдена: {IMAGES_DIR}")
        return None
    allowed_exts = {".png", ".jpg", ".jpeg", ".webp"}
    for file in IMAGES_DIR.iterdir():
        if file.is_file() and file.stem.lower() == key.lower() and file.suffix.lower() in allowed_exts:
            return file
    logging.warning(f"Файл для '{key}' не найден в {IMAGES_DIR}. Доступные файлы: {[f.name for f in IMAGES_DIR.iterdir()]}")
    return None

def get_photo_source(key: str):
    """Возвращает file_id из кэша или FSInputFile с диска."""
    if key in photo_cache:
        return photo_cache[key]
    path = find_image_path(key)
    if path:
        return FSInputFile(path)
    return None

TEXTS = {
    "en": {
        "welcome": (
            "👋 <b>Hello!</b>\n\n"
            "Welcome to our digital goods store. Crypto payments only.\n\n"
            "🛍 <b>What are you looking for?</b> Choose from the buttons below:"
        ),
        "switch_lang_btn": "🇷🇺 Русский",
        "buy_btn": "🛒 Buy Now",
        "back_btn": "🔙 Back",
        "cancel_btn": "🔙 Cancel Order",
        "yes_btn": "🟢 Yes",
        "no_btn": "🔴 No",
        "ask_qty": (
            "{title}\n\n"
            "🔢 <b>How many units do you want to buy?</b>\n"
            "Please send a number in this chat.{min_note}"
        ),
        "min_note": "\n⚠️ <b>Minimum order:</b> {min_qty} units",
        "invalid_qty": "❌ Please enter a valid number (e.g. <code>5</code> or <code>10</code>).",
        "min_qty_err": "⚠️ Minimum order for {title} is <b>{min_qty} units</b>. Please enter {min_qty} or more:",
        "confirm_order": (
            "⚠️ <b>Order Confirmation</b>\n\n"
            "📦 <b>Product:</b> {title}\n"
            "🔢 <b>Quantity:</b> {qty} units\n"
            "💵 <b>Unit price:</b> ${unit_price}\n"
            "💰 <b>Total to pay:</b> <b>${total_price}</b>\n\n"
            "Are you sure you want to confirm this order?"
        ),
        "session_expired": "Session expired, please start again.",
        "order_created": (
            "⏳ <b>Order Created!</b>\n\n"
            "📦 <b>Item:</b> {title}\n"
            "🔢 <b>Quantity:</b> {qty} units\n"
            "💰 <b>Total:</b> <b>${total_price}</b>\n\n"
            "Please wait a moment — our manager is preparing the crypto wallet address for your payment and will send it right here."
        ),
        "wallet_header": "💳 <b>Payment Wallet Details:</b>",
        "wallet_footer": "📩 <b>After completing the transfer, please send your transaction hash (TXID) or a screenshot directly to this chat.</b>",
        "hash_received": (
            "✅ <b>Thank you! Your transaction details have been received.</b>\n\n"
            "⏳ We are verifying your payment. Your product will be delivered right here in this chat shortly!"
        ),
    },
    "ru": {
        "welcome": (
            "👋 <b>Привет!</b>\n\n"
            "Добро пожаловать в наш магазин цифровых товаров. Оплата только криптовалютой.\n\n"
            "🛍 <b>Что вас интересует?</b> Выберите нужный раздел ниже:"
        ),
        "switch_lang_btn": "🇬🇧 English",
        "buy_btn": "🛒 Купить сейчас",
        "back_btn": "🔙 Назад",
        "cancel_btn": "🔙 Отменить заказ",
        "yes_btn": "🟢 Да",
        "no_btn": "🔴 Нет",
        "ask_qty": (
            "{title}\n\n"
            "🔢 <b>Сколько штук вы хотите купить?</b>\n"
            "Отправьте число в этот чат.{min_note}"
        ),
        "min_note": "\n⚠️ <b>Минимальный заказ:</b> {min_qty} шт.",
        "invalid_qty": "❌ Пожалуйста, введите корректное число (например: <code>5</code> или <code>10</code>).",
        "min_qty_err": "⚠️ Минимальный заказ для {title} — <b>{min_qty} шт.</b> Пожалуйста, введите {min_qty} или больше:",
        "confirm_order": (
            "⚠️ <b>Подтверждение заказа</b>\n\n"
            "📦 <b>Товар:</b> {title}\n"
            "🔢 <b>Количество:</b> {qty} шт.\n"
            "💵 <b>Цена за шт.:</b> ${unit_price}\n"
            "💰 <b>Итого к оплате:</b> <b>${total_price}</b>\n\n"
            "Вы уверены, что хотите подтвердить этот заказ?"
        ),
        "session_expired": "Сессия истекла, пожалуйста, начните заново.",
        "order_created": (
            "⏳ <b>Заказ создан!</b>\n\n"
            "📦 <b>Товар:</b> {title}\n"
            "🔢 <b>Количество:</b> {qty} шт.\n"
            "💰 <b>Итого:</b> <b>${total_price}</b>\n\n"
            "Пожалуйста, подождите немного — менеджер уже готовит адрес крипто-кошелька для оплаты и отправит его прямо сюда."
        ),
        "wallet_header": "💳 <b>Реквизиты кошелька для оплаты:</b>",
        "wallet_footer": "📩 <b>После перевода отправьте хэш транзакции (TXID) или скриншот чека прямо в этот чат.</b>",
        "hash_received": (
            "✅ <b>Спасибо! Данные об оплате получены.</b>\n\n"
            "⏳ Мы проверяем транзакцию. Ваш товар скоро придёт прямо в этот чат!"
        ),
    },
}

PRODUCTS = {
    "gpt_plus": {
        "btn": {"en": "1. ChatGPT Plus", "ru": "1. ChatGPT Plus"},
        "title": "🤖 <b>ChatGPT Plus</b>",
        "min_qty": 1,
        "desc": {
            "en": (
                "🤖 <b>ChatGPT Plus</b>\n\n"
                "🔑 <b>Format:</b> Ready-to-use account (1 month)\n"
                "💰 <b>Pricing:</b>\n"
                "• 1–9 units: <b>$6</b> each\n"
                "• 10–24 units: <b>$5</b> each\n"
                "• 25+ units: <b>$4</b> each\n\n"
                "🪙 <b>Payment:</b> Crypto payments only"
            ),
            "ru": (
                "🤖 <b>ChatGPT Plus</b>\n\n"
                "🔑 <b>Формат:</b> Готовый аккаунт (подписка 1 месяц)\n"
                "💰 <b>Цены:</b>\n"
                "• 1–9 шт.: <b>$6</b> / шт.\n"
                "• 10–24 шт.: <b>$5</b> / шт.\n"
                "• 25+ шт.: <b>$4</b> / шт.\n\n"
                "🪙 <b>Оплата:</b> Только криптовалюта"
            ),
        },
    },
    "codex_cdk": {
        "btn": {"en": "2. Codex Phone Verification CDK", "ru": "2. Codex Phone Verification CDK"},
        "title": "🤖 <b>Codex Phone Verification CDK</b>",
        "min_qty": 1,
        "desc": {
            "en": (
                "🤖 <b>Codex Phone Verification CDK</b>\n\n"
                "🔑 <b>Format:</b> Phone verification &amp; Codex activation key\n"
                "💰 <b>Pricing:</b>\n"
                "• 1–9 units: <b>$2</b> each\n"
                "• 10+ units: <b>$1.50</b> each\n\n"
                "🪙 <b>Payment:</b> Crypto payments only"
            ),
            "ru": (
                "🤖 <b>Codex Phone Verification CDK</b>\n\n"
                "🔑 <b>Формат:</b> Ключ для верификации номера и активации Codex\n"
                "💰 <b>Цены:</b>\n"
                "• 1–9 шт.: <b>$2</b> / шт.\n"
                "• 10+ шт.: <b>$1.50</b> / шт.\n\n"
                "🪙 <b>Оплата:</b> Только криптовалюта"
            ),
        },
    },
    "gpt_business": {
        "btn": {"en": "3. ChatGPT Business", "ru": "3. ChatGPT Business"},
        "title": "🤖 <b>ChatGPT Business Team NW (5 Slots)</b>",
        "min_qty": 5,
        "desc": {
            "en": (
                "🤖 <b>ChatGPT Business Team NW (5 Slots)</b>\n\n"
                "🔑 <b>Format:</b> Team workspace (5 slots)\n"
                "💰 <b>Price:</b> <b>$5.00</b> each\n"
                "📦 <b>Minimum order:</b> 5 units\n\n"
                "🪙 <b>Payment:</b> Crypto payments only"
            ),
            "ru": (
                "🤖 <b>ChatGPT Business Team NW (5 Slots)</b>\n\n"
                "🔑 <b>Формат:</b> Командный воркспейс (5 слотов)\n"
                "💰 <b>Цена:</b> <b>$5.00</b> / шт.\n"
                "📦 <b>Минимальный заказ:</b> 5 шт.\n\n"
                "🪙 <b>Оплата:</b> Только криптовалюта"
            ),
        },
    },
    "prompt": {
        "btn": {"en": "4. Prompt", "ru": "4. Промпт (Prompt)"},
        "title": "🧠 <b>Unique ChatGPT Limit-Bypass Prompt</b>",
        "min_qty": 1,
        "desc": {
            "en": (
                "🧠 <b>Unique ChatGPT Limit-Bypass Prompt</b>\n\n"
                "🔑 <b>Format:</b> Exclusive prompt that lets you use ChatGPT without spending message limits\n"
                "💰 <b>Price:</b> <b>$2</b> each\n\n"
                "🪙 <b>Payment:</b> Crypto payments only"
            ),
            "ru": (
                "🧠 <b>Уникальный промпт для обхода лимитов ChatGPT</b>\n\n"
                "🔑 <b>Формат:</b> Эксклюзивный промпт, позволяющий пользоваться ChatGPT без траты лимитов\n"
                "💰 <b>Цена:</b> <b>$2</b> / шт.\n\n"
                "🪙 <b>Оплата:</b> Только криптовалюта"
            ),
        },
    },
}

def calculate_price(prod_key: str, qty: int) -> tuple[float, float]:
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
            sent = await target.answer_photo(photo=photo, caption=text, reply_markup=reply_markup)
            if sent.photo and image_key not in photo_cache:
                photo_cache[image_key] = sent.photo[-1].file_id
        else:
            await target.answer(text=text, reply_markup=reply_markup)
        return

    msg = target.message
    if photo:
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
    else:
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

@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    lang = get_lang(message.from_user.id)
    if message.from_user.id == OWNER_ID:
        found = [k for k in ("welcome", "gpt_plus", "codex_cdk", "gpt_business", "prompt") if find_image_path(k)]
        await message.answer(
            "👑 <b>Admin Mode Active</b>\n"
            f"🖼 <b>Найдено баннеров в папке images:</b> {len(found)} из 5 ({', '.join(found) or 'нет'})\n\n"
            "1️⃣ Когда клиент выберет количество и нажмёт <b>Yes / Да</b>, тебе придёт заявка.\n"
            "2️⃣ Сделай <b>Reply</b> на заявку и скинь адрес кошелька — бот сам попросит у клиента хэш.\n"
            "3️⃣ Когда клиент скинет хэш/скрин, сделай <b>Reply</b> на сообщение с хэшем и отправь файл/товар."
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

    min_note = TEXTS[lang]["min_note"].format(min_qty=product["min_qty"]) if product["min_qty"] > 1 else ""
    back_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=TEXTS[lang]["back_btn"], callback_data=f"prod:{prod_key}")]]
    )

    await edit_screen_text(
        callback,
        TEXTS[lang]["ask_qty"].format(title=product["title"], min_note=min_note),
        back_kb,
    )
    await callback.answer()

@dp.message(OrderState.waiting_for_qty)
async def process_quantity(message: types.Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    data = await state.get_data()
    prod_key = data.get("prod_key")
    product = PRODUCTS[prod_key]

    if not message.text or not message.text.strip().isdigit():
        await message.answer(TEXTS[lang]["invalid_qty"])
        return

    qty = int(message.text.strip())
    min_qty = product["min_qty"]

    if qty < min_qty:
        await message.answer(TEXTS[lang]["min_qty_err"].format(title=product["title"], min_qty=min_qty))
        return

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
        "🆕 <b>NEW ORDER (STEP 1: SEND WALLET)</b>\n\n"
        f"👤 <b>Client:</b> {user.full_name} ({username})\n"
        f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
        f"🌐 <b>Language:</b> {lang.upper()}\n"
        f"📦 <b>Product:</b> {product['title']}\n"
        f"🔢 <b>Quantity:</b> {qty} units (${fmt_price(unit_price)} each)\n"
        f"💰 <b>Total:</b> <b>${fmt_price(total_price)}</b>\n\n"
        "👇 <i>Сделай Reply на это сообщение и отправь кошелёк для оплаты:</i>"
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
        "💸 <b>PAYMENT HASH RECEIVED (STEP 2: SEND PRODUCT)</b>\n\n"
        f"👤 <b>Client:</b> {user.full_name} ({username})\n"
        f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
        f"🌐 <b>Language:</b> {lang.upper()}\n"
        f"📦 <b>Product:</b> {prod_title}\n"
        f"🔢 <b>Quantity:</b> {qty} units\n"
        f"💰 <b>Total:</b> <b>${fmt_price(total_price)}</b>\n\n"
        "👇 <i>Сделай Reply на ЭТО сообщение и отправь файл/данные товара:</i>"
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
            "⚠️ Не найден <code>User ID</code>. Делай Reply именно на карточку от бота, где есть строка <code>User ID: ...</code>."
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
            await message.answer(f"✅ Кошелёк отправлен клиенту (ID: <code>{client_id}</code>). Бот ждёт от него хэш!")
        else:
            await message.copy_to(chat_id=client_id)
            await client_state.clear()
            await message.answer(f"✅ Товар/файл успешно доставлен клиенту (ID: <code>{client_id}</code>)!")

    except Exception as e:
        await message.answer(f"❌ Ошибка при отправке клиенту: <code>{e}</code>")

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
