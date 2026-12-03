import asyncio
import json
import logging
import os
import re
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton,
    InlineQuery, InlineQueryResultArticle, InputTextMessageContent,
    LinkPreviewOptions,
    WebAppInfo,
)

BASE_DIR = Path(__file__).resolve().parent
try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass

BOT_TOKEN = os.getenv("BOT_TOKEN")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN не задан в переменных окружения")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("nft-market")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# Настройки Mini App
MINI_APP_URL = os.getenv("MINI_APP_URL", "https://sethomi.github.io/opnsit/")

def get_start_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Открыть STR", web_app=WebAppInfo(url=MINI_APP_URL))]
    ])

SELLER_FILE = BASE_DIR / "sellers.json"
INITIAL_SELLER_IDS = {8457857107, 8766135050, 5598926953}

def _load_sellers() -> tuple[set[int], set[str]]:
    ids = set(INITIAL_SELLER_IDS)
    usernames: set[str] = set()
    if SELLER_FILE.exists():
        try:
            data = json.loads(SELLER_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                ids.update(int(x) for x in data.get("ids", []))
                usernames.update(str(x).lstrip("@").lower() for x in data.get("usernames", []))
            elif isinstance(data, list):
                for item in data:
                    s = str(item).strip()
                    if s.isdigit():
                        ids.add(int(s))
                    else:
                        usernames.add(s.lstrip("@").lower())
        except Exception:
            log.exception("Не удалось прочитать sellers.json")
    return ids, usernames

def _save_sellers() -> None:
    try:
        SELLER_FILE.write_text(
            json.dumps(
                {"ids": list(SELLER_IDS), "usernames": list(SELLER_USERNAMES)},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception:
        log.exception("Не удалось сохранить sellers.json")

SELLER_IDS, SELLER_USERNAMES = _load_sellers()

def is_registered_seller(user_id: int, username: str | None = None) -> bool:
    if user_id in SELLER_IDS:
        return True
    if username and username.lower().lstrip("@") in SELLER_USERNAMES:
        SELLER_IDS.add(user_id)
        _save_sellers()
        return True
    return False

NOT_REGISTERED_TEXT = "К сожалению, вы не зарегистрированы в нашей программе продавцов NFT."

BALANCE_FILE = BASE_DIR / "user_balances.json"

def _load_balances() -> dict[int, int]:
    if BALANCE_FILE.exists():
        try:
            raw = json.loads(BALANCE_FILE.read_text(encoding="utf-8"))
            return {int(k): int(v) for k, v in raw.items()}
        except Exception:
            log.exception("Не удалось прочитать балансы")
    return {}

def _save_balances() -> None:
    try:
        BALANCE_FILE.write_text(
            json.dumps({str(k): v for k, v in user_balances.items()}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        log.exception("Не удалось сохранить балансы")

user_balances: dict[int, int] = _load_balances()

def get_balance(user_id: int) -> int:
    return user_balances.get(user_id, 0)

def add_balance(user_id: int, amount: int) -> None:
    user_balances[user_id] = get_balance(user_id) + amount
    _save_balances()

@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    await message.answer(
        "Добро пожаловать в STR! Находите, обменивайте и коллекционируйте уникальные цифровые подарки на нашей торговой площадке. Начните исследовать прямо сейчас! ",
        reply_markup=get_start_keyboard(),
    )

@dp.message(lambda msg: bool(msg.text and msg.text.split()[0].lower() in {".auth", "/auth", ".add", "/add"}))
async def cmd_auth_seller(message: Message) -> None:
    sender_id = message.from_user.id
    sender_username = message.from_user.username
    if not is_registered_seller(sender_id, sender_username):
        await message.answer("Команда для зарегистрированных продавцов NFT.")
        return

    parts = (message.text or "").split()
    if len(parts) != 2:
        await message.answer("Формат: .auth <ID или @username>\nПримеры:\n.auth 123456789\n.auth @username")
        return

    target = parts[1].strip()

    if target.isdigit():
        new_id = int(target)
        if new_id == sender_id:
            await message.answer("Вы уже зарегистрированы в программе продавцов.")
            return
        if new_id in SELLER_IDS:
            await message.answer(f"✅ Пользователь с ID {new_id} уже зарегистрирован.")
            return
        SELLER_IDS.add(new_id)
        _save_sellers()
        total = len(SELLER_IDS) + len(SELLER_USERNAMES)
        await message.answer(
            f"✅ Пользователь с ID {new_id} зарегистрирован в программе продавцов NFT.\nВсего продавцов: {total}"
        )
        return

    clean_username = target.lstrip("@").lower()
    if not clean_username:
        await message.answer("❌ Укажите корректный юзернейм или ID.")
        return

    if sender_username and clean_username == sender_username.lower():
        await message.answer("Вы уже зарегистрированы в программе продавцов.")
        return

    if clean_username in SELLER_USERNAMES:
        await message.answer(f"✅ Пользователь @{clean_username} уже зарегистрирован.")
        return

    resolved_id: int | None = None
    try:
        chat = await bot.get_chat(f"@{clean_username}")
        resolved_id = chat.id
    except Exception:
        pass

    SELLER_USERNAMES.add(clean_username)
    if resolved_id:
        SELLER_IDS.add(resolved_id)
    _save_sellers()

    total = len(SELLER_IDS) + len(SELLER_USERNAMES)
    if resolved_id:
        await message.answer(
            f"✅ Пользователь @{clean_username} (ID: {resolved_id}) зарегистрирован в программе продавцов NFT.\nВсего продавцов: {total}"
        )
    else:
        await message.answer(
            f"✅ Пользователь @{clean_username} зарегистрирован в программе продавцов NFT.\nВсего продавцов: {total}"
        )

@dp.message(lambda msg: bool(msg.text and msg.text.split()[0].lower() in {".sellers", "/sellers"}))
async def cmd_sellers(message: Message) -> None:
    if not is_registered_seller(message.from_user.id, message.from_user.username):
        await message.answer("Команда для зарегистрированных продавцов NFT.")
        return

    lines = []
    idx = 1
    for sid in sorted(SELLER_IDS):
        lines.append(f"{idx}. ID: {sid}")
        idx += 1
    for uname in sorted(SELLER_USERNAMES):
        lines.append(f"{idx}. @{uname}")
        idx += 1

    total = len(lines)
    await message.answer(f"👥 Зарегистрированные продавцы ({total}):\n" + "\n".join(lines))

async def edit_callback_message_markup(call: CallbackQuery, reply_markup: InlineKeyboardMarkup | None) -> bool:
    if call.inline_message_id:
        await bot.edit_message_reply_markup(inline_message_id=call.inline_message_id, reply_markup=reply_markup)
        return True
    if call.message is not None:
        await bot.edit_message_reply_markup(
            chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=reply_markup
        )
        return True
    return False

@dp.inline_query()
async def handle_inline_query(inline_query: InlineQuery) -> None:
    query_text = inline_query.query.strip()
    if not query_text:
        await inline_query.answer([], cache_time=1, is_personal=True)
        return
    if not is_registered_seller(inline_query.from_user.id, inline_query.from_user.username):
        await inline_query.answer([InlineQueryResultArticle(
            id="not_registered", title="📋 Программа продавцов NFT", description=NOT_REGISTERED_TEXT,
            input_message_content=InputTextMessageContent(message_text=NOT_REGISTERED_TEXT),
        )], cache_time=1, is_personal=True)
        return
    match = re.search(r"(https://t\.me/nft/\S+)\s+([\d.]+)", query_text)
    if not match:
        await inline_query.answer([InlineQueryResultArticle(
            id="error", title="❌ Неверный формат", description="Введи: https://t.me/nft/... Цена",
            input_message_content=InputTextMessageContent(message_text="Ошибка формата оффера."),
        )], cache_time=1, is_personal=True)
        return
    nft_link = match.group(1)
    price_str = match.group(2)
    nft_name = nft_link.split("/")[-1].replace("-", " #")
    sender_username = inline_query.from_user.username
    if not sender_username:
        await inline_query.answer([InlineQueryResultArticle(
            id="no_username", title="❌ У вас нет username",
            description="Установите username в настройках Telegram, чтобы отправлять офферы.",
            input_message_content=InputTextMessageContent(message_text="Установите username."),
        )], cache_time=1, is_personal=True)
        return

    results: list[InlineQueryResultArticle] = []
    try:
        stars_price = int(float(price_str))
        stars_offer_text = (
            f"Пользователь предлагает Вам {stars_price} ⭐ за <a href='{nft_link}'>{nft_name}</a>.\n\n"
            "Предложение действует ещё 5 ч. 59 м.."
        )
        stars_keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Отклонить", callback_data="reject_offer"),
            InlineKeyboardButton(
                text="Принять",
                callback_data=f"accept|{stars_price}|{nft_name}|{sender_username}",
            ),
        ]])
        results.append(InlineQueryResultArticle(
            id="offer_stars", title="Оффер NFT (за звёзды)", description=f"Цена: {stars_price} ⭐",
            input_message_content=InputTextMessageContent(
                message_text=stars_offer_text, parse_mode="HTML",
                link_preview_options=LinkPreviewOptions(url=nft_link, show_above_text=True),
            ),
            reply_markup=stars_keyboard,
        ))
    except ValueError:
        pass

    gram_offer_text = (
        f"Пользователь предлагает Вам {price_str} GRAM за <a href='{nft_link}'>{nft_name}</a>.\n\n"
        "Предложение действует ещё 5 ч. 59 м.."
    )
    gram_keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Отклонить", callback_data="greject_offer"),
        InlineKeyboardButton(
            text="Принять",
            callback_data=f"gaccept|{price_str}|{nft_name}|{sender_username}",
        ),
    ]])
    results.append(InlineQueryResultArticle(
        id="offer_gram", title="Оффер NFT (за GRAM)", description=f"Цена: {price_str} GRAM",
        input_message_content=InputTextMessageContent(
            message_text=gram_offer_text, parse_mode="HTML",
            link_preview_options=LinkPreviewOptions(url=nft_link, show_above_text=True),
        ),
        reply_markup=gram_keyboard,
    ))
    await inline_query.answer(results, cache_time=1, is_personal=True)

@dp.callback_query(F.data.startswith("accept|"))
async def handle_accept_offer(call: CallbackQuery) -> None:
    parts = (call.data or "").split("|", 3)
    if len(parts) != 4:
        await call.answer("Некорректные данные оффера.", show_alert=True)
        return
    _, price, nft_name, sender_username = parts
    try:
        price_int = int(float(price))
    except ValueError:
        await call.answer("Некорректная цена оффера.", show_alert=True)
        return
    add_balance(call.from_user.id, price_int)
    # Передаём NFT именно автору оффера
    transfer_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Передать NFT", url=f"tg://send_gift?to=@{sender_username}")]
    ])
    try:
        edited = await edit_callback_message_markup(call, transfer_keyboard)
    except Exception:
        log.exception("Не удалось обновить клавиатуру принятого оффера")
        await call.answer("Не удалось обновить кнопки оффера. Попробуйте ещё раз.", show_alert=True)
        return
    if not edited:
        await call.answer("Не удалось найти сообщение с оффером.", show_alert=True)
        return
    await call.answer(
        f"Предложение на {nft_name} принято.\n\n"
        f"Для завершения сделки передайте NFT пользователю @{sender_username}.\n"
        f"Сумма оффера: {price_int} ⭐",
        show_alert=True,
    )

@dp.callback_query(F.data == "reject_offer")
async def handle_reject_offer(call: CallbackQuery) -> None:
    try:
        edited = await edit_callback_message_markup(call, None)
    except Exception:
        log.exception("Не удалось убрать кнопки отклонённого оффера")
        await call.answer("Не удалось обновить сообщение с оффером.", show_alert=True)
        return
    if not edited:
        await call.answer("Не удалось найти сообщение с оффером.", show_alert=True)
        return
    await call.answer("❌ Вы отклонили оффер.\n\nСделка отменена. Звёзды не списаны.", show_alert=True)

@dp.callback_query(F.data.startswith("gaccept|"))
async def handle_gram_accept_offer(call: CallbackQuery) -> None:
    parts = (call.data or "").split("|", 3)
    if len(parts) != 4:
        await call.answer("Некорректные данные оффера.", show_alert=True)
        return
    _, price, nft_name, sender_username = parts
    # Передаём NFT именно автору оффера
    transfer_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Передать NFT", url=f"tg://send_gift?to=@{sender_username}")]
    ])
    try:
        edited = await edit_callback_message_markup(call, transfer_keyboard)
    except Exception:
        log.exception("Не удалось обновить клавиатуру принятого GRAM оффера")
        await call.answer("Не удалось обновить кнопки оффера. Попробуйте ещё раз.", show_alert=True)
        return
    if not edited:
        await call.answer("Не удалось найти сообщение с оффером.", show_alert=True)
        return
    await call.answer(
        f"Предложение на {nft_name} принято.\n\n"
        f"Для завершения сделки передайте NFT пользователю @{sender_username}.\n"
        f"Сумма оффера: {price} GRAM",
        show_alert=True,
    )

@dp.callback_query(F.data == "greject_offer")
async def handle_gram_reject_offer(call: CallbackQuery) -> None:
    try:
        edited = await edit_callback_message_markup(call, None)
    except Exception:
        log.exception("Не удалось убрать кнопки отклонённого GRAM оффера")
        await call.answer("Не удалось обновить сообщение с оффером.", show_alert=True)
        return
    if not edited:
        await call.answer("Не удалось найти сообщение с оффером.", show_alert=True)
        return
    await call.answer("❌ Вы отклонили оффер.\n\nСделка отменена. GRAM не списаны.", show_alert=True)

async def main() -> None:
    log.info("Запуск бота...")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
