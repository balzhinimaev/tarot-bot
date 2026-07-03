"""Картинки карт: локальные файлы колоды + кэш telegram file_id в Redis."""

from pathlib import Path

from aiogram.types import FSInputFile
from redis.asyncio import Redis

from services.tarot_service import DrawnCard

ASSETS_DIR = Path(__file__).parent.parent / "assets"
CARDS_DIR = ASSETS_DIR / "cards"
COVER_PATH = ASSETS_DIR / "cover.jpg"


class CardImageService:
    """Отдаёт фото карт для отправки.

    После первой загрузки файла Telegram возвращает file_id — кэшируем его
    в Redis (ключ включает id бота: file_id привязан к боту) и дальше
    отправляем без повторной загрузки.
    """

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    @staticmethod
    def file_for(drawn_card: DrawnCard) -> Path:
        name = f"{drawn_card.card.id}.jpg"
        return CARDS_DIR / "reversed" / name if drawn_card.reversed else CARDS_DIR / name

    def available(self, drawn: list[DrawnCard]) -> bool:
        """Есть ли на диске картинки для всех карт расклада."""
        return all(self.file_for(dc).exists() for dc in drawn)

    @staticmethod
    def _key(bot_id: int, drawn_card: DrawnCard) -> str:
        orientation = "r" if drawn_card.reversed else "u"
        return f"tarot:file_id:{bot_id}:{drawn_card.card.id}:{orientation}"

    async def get_media(self, bot_id: int, drawn_card: DrawnCard) -> str | FSInputFile:
        """file_id из кэша или локальный файл для первой загрузки."""
        cached = await self.redis.get(self._key(bot_id, drawn_card))
        if cached:
            return cached.decode() if isinstance(cached, bytes) else str(cached)
        return FSInputFile(self.file_for(drawn_card))

    async def remember(self, bot_id: int, drawn_card: DrawnCard, file_id: str) -> None:
        await self.redis.set(self._key(bot_id, drawn_card), file_id)

    async def forget(self, bot_id: int, drawn: list[DrawnCard]) -> None:
        """Сброс кэша (например, file_id протух после смены токена бота)."""
        await self.redis.delete(*[self._key(bot_id, dc) for dc in drawn])

    # --- Обложка бота (assets/cover.jpg) ---

    @staticmethod
    def _cover_key(bot_id: int) -> str:
        return f"tarot:file_id:{bot_id}:cover"

    async def get_cover(self, bot_id: int) -> str | FSInputFile | None:
        """Обложка: file_id из кэша или файл. None — обложка не сгенерирована."""
        cached = await self.redis.get(self._cover_key(bot_id))
        if cached:
            return cached.decode() if isinstance(cached, bytes) else str(cached)
        if not COVER_PATH.exists():
            return None
        return FSInputFile(COVER_PATH)

    async def remember_cover(self, bot_id: int, file_id: str) -> None:
        await self.redis.set(self._cover_key(bot_id), file_id)

    async def forget_cover(self, bot_id: int) -> None:
        await self.redis.delete(self._cover_key(bot_id))
