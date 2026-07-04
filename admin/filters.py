"""Фильтр доступа к админке по ADMIN_IDS из конфига."""

from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message

from core.config import Settings


class IsAdmin(BaseFilter):
    async def __call__(self, event: Message | CallbackQuery, settings: Settings) -> bool:
        return event.from_user is not None and event.from_user.id in settings.admin_ids


def parse_user_query(text: str) -> tuple[int | None, str | None, str | None]:
    """Разбирает запрос поиска пользователя.

    '123456' → (tg_id, None, None); 'a@b.com' → (None, None, email);
    '@name' или 'name' → (None, username, None).
    """
    raw = text.strip()
    if not raw:
        return None, None, None
    if raw.isdigit():
        return int(raw), None, None
    # email: символ @ не в начале и после него есть точка (веб-пользователи)
    if "@" in raw[1:] and "." in raw.split("@", 1)[-1]:
        return None, None, raw.lower()
    return None, raw.lstrip("@"), None
