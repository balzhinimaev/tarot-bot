"""Тесты сервиса картинок карт и целостности ассетов колоды."""

from aiogram.types import FSInputFile

from services.card_image_service import CardImageService
from services.tarot_service import DrawnCard, TarotService


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def set(self, key: str, value: str) -> None:
        self.data[key] = value

    async def delete(self, *keys: str) -> None:
        for key in keys:
            self.data.pop(key, None)


BOT_ID = 42


def make_service() -> CardImageService:
    # Утиная типизация вместо настоящего Redis — как в test_limits.py
    return CardImageService(FakeRedis())  # type: ignore[arg-type]


def make_drawn(reversed_: bool = False) -> DrawnCard:
    card = TarotService().cards["major_00"]
    return DrawnCard(card=card, reversed=reversed_, position="Карта дня")


async def test_all_78_cards_have_images_both_orientations() -> None:
    tarot = TarotService()
    assert len(tarot.cards) == 78
    for card in tarot.cards.values():
        for reversed_ in (False, True):
            drawn = DrawnCard(card=card, reversed=reversed_, position="x")
            assert CardImageService.file_for(drawn).exists(), card.id


async def test_image_path_filled_in_deck() -> None:
    tarot = TarotService()
    for card in tarot.cards.values():
        assert card.image_path == f"assets/cards/{card.id}.jpg"


async def test_reversed_card_uses_reversed_file() -> None:
    upright = CardImageService.file_for(make_drawn(False))
    reversed_ = CardImageService.file_for(make_drawn(True))
    assert upright != reversed_
    assert reversed_.parent.name == "reversed"


async def test_get_media_first_file_then_cached_id() -> None:
    service = make_service()
    drawn = make_drawn()

    first = await service.get_media(BOT_ID, drawn)
    assert isinstance(first, FSInputFile)

    await service.remember(BOT_ID, drawn, "file_id_123")
    second = await service.get_media(BOT_ID, drawn)
    assert second == "file_id_123"


async def test_cache_is_per_bot_and_orientation() -> None:
    service = make_service()
    await service.remember(BOT_ID, make_drawn(False), "upright_id")

    assert await service.get_media(BOT_ID, make_drawn(True)) != "upright_id"
    assert isinstance(await service.get_media(BOT_ID + 1, make_drawn(False)), FSInputFile)


async def test_forget_clears_cache() -> None:
    service = make_service()
    drawn = make_drawn()
    await service.remember(BOT_ID, drawn, "file_id_123")
    await service.forget(BOT_ID, [drawn])
    assert isinstance(await service.get_media(BOT_ID, drawn), FSInputFile)


async def test_cover_file_then_cached_id() -> None:
    service = make_service()

    first = await service.get_cover(BOT_ID)
    assert isinstance(first, FSInputFile)  # assets/cover.jpg сгенерирована

    await service.remember_cover(BOT_ID, "cover_id")
    assert await service.get_cover(BOT_ID) == "cover_id"

    await service.forget_cover(BOT_ID)
    assert isinstance(await service.get_cover(BOT_ID), FSInputFile)
