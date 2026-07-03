"""Фильтр доступа к админке по ADMIN_IDS из конфига."""

from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message

from core.config import Settings


class IsAdmin(BaseFilter):
    async def __call__(self, event: Message | CallbackQuery, settings: Settings) -> bool:
        return event.from_user is not None and event.from_user.id in settings.admin_ids


def parse_user_query(text: str) -> tuple[int | None, str | None]:
    """Разбирает запрос поиска: '123456' → (tg_id, None), '@name' или 'name' → (None, username)."""
    query = text.strip().lstrip("@")
    if not query:
        return None, None
    if query.isdigit():
        return int(query), None
    return None, query
