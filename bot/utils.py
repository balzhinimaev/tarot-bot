"""Вспомогательные функции бота."""

import re

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup, Message

from services.card_image_service import CardImageService

# Источник: латиница, цифры, дефис, подчёркивание; до 128 символов
SOURCE_RE = re.compile(r"^[A-Za-z0-9_\-]{1,128}$")


def parse_start_payload(payload: str | None) -> str | None:
    """Парсит deep-link параметр /start <payload> в источник трафика.

    Возвращает None, если параметр пустой или содержит недопустимые символы.
    Реферальные ссылки имеют вид ref_<tg_id> и тоже сохраняются как источник.
    """
    if not payload:
        return None
    payload = payload.strip()
    if not SOURCE_RE.match(payload):
        return None
    return payload


REF_RE = re.compile(r"^ref_(\d{1,20})$")


def parse_ref_inviter(source: str | None) -> int | None:
    """Достаёт tg_id пригласившего из источника вида ref_<tg_id>."""
    if not source:
        return None
    match = REF_RE.match(source)
    return int(match.group(1)) if match else None


def split_long_message(text: str, max_length: int = 4000) -> list[str]:
    """Режет длинный текст на части по абзацам (лимит Telegram — 4096 символов)."""
    if len(text) <= max_length:
        return [text]
    parts: list[str] = []
    current = ""
    for paragraph in text.split("\n\n"):
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) > max_length and current:
            parts.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


async def send_cover_photo(
    message: Message,
    card_images: CardImageService,
    caption: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> bool:
    """Шлёт обложку бота с подписью. False — обложки нет, вызывающий шлёт текст."""
    assert message.bot is not None
    bot_id = message.bot.id
    media = await card_images.get_cover(bot_id)
    if media is None:
        return False
    try:
        sent = await message.answer_photo(media, caption=caption, reply_markup=reply_markup)
    except TelegramBadRequest:
        # Кэшированный file_id протух — сбрасываем и загружаем файл заново
        await card_images.forget_cover(bot_id)
        media = await card_images.get_cover(bot_id)
        if media is None:
            return False
        sent = await message.answer_photo(media, caption=caption, reply_markup=reply_markup)
    if sent.photo:
        await card_images.remember_cover(bot_id, sent.photo[-1].file_id)
    return True
