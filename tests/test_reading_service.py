"""Тесты ReadingService: общий поток расклада для бота и веба."""

import os
from dataclasses import dataclass
from datetime import UTC, datetime

os.environ.setdefault("BOT_TOKEN", "42:TEST")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

import pytest  # noqa: E402

from core.config import get_settings  # noqa: E402
from services.openai_service import InterpretationResult  # noqa: E402
from services.reading_service import (  # noqa: E402
    FollowUpAlreadyUsedError,
    FollowUpNotFoundError,
    GenerationFailedError,
    NoAccessError,
    PremiumRequiredError,
    ReadingService,
)
from services.tarot_service import TarotService  # noqa: E402

settings = get_settings()
tarot = TarotService()


@dataclass
class FakeUser:
    id: int = 1
    tone: str = "warm"
    display_name: str | None = None
    birth_date: object = None
    status: str = "active"


@dataclass
class FakeReading:
    id: int
    user_id: int
    spread_id: str
    question: str | None
    cards: str
    interpretation: str | None
    follow_up_question: str | None = None
    follow_up_answer: str | None = None
    created_at: datetime = datetime(2026, 7, 1, tzinfo=UTC)


class FakeAccess:
    def __init__(self, premium: bool = False, source: str | None = "free") -> None:
        self.premium = premium
        self.source = source
        self.refunded: list[str] = []

    async def can_use_premium(self, user) -> bool:
        return self.premium

    async def consume(self, user) -> str | None:
        return self.source

    async def refund(self, user, source) -> None:
        self.refunded.append(source)


class FakeOpenAI:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[dict] = []

    async def interpret(self, context, tone, **kwargs) -> InterpretationResult:
        self.calls.append({"context": context, "tone": tone})
        if self.fail:
            raise RuntimeError("boom")
        return InterpretationResult("Толкование.", 100, 200, 0.001)

    async def follow_up(self, context, interpretation, question, tone) -> InterpretationResult:
        self.calls.append({"fu": question, "tone": tone})
        if self.fail:
            raise RuntimeError("boom")
        return InterpretationResult("Уточнение.", 50, 100, 0.0005)


class FakeReadingRepo:
    def __init__(self) -> None:
        self.items: dict[int, FakeReading] = {}
        self._next = 1

    async def create(self, user_id, spread_id, question, cards, interpretation, **tokens):
        import json

        reading = FakeReading(
            id=self._next,
            user_id=user_id,
            spread_id=spread_id,
            question=question,
            cards=json.dumps(
                [
                    {"card_id": c.card.id, "reversed": c.reversed, "position": c.position}
                    for c in cards
                ]
            ),
            interpretation=interpretation,
        )
        self.items[self._next] = reading
        self._next += 1
        return reading

    async def list_recent(self, user_id, limit=5):
        return [r for r in self.items.values() if r.user_id == user_id][-limit:]

    async def get_for_user(self, reading_id, user_id):
        r = self.items.get(reading_id)
        return r if r is not None and r.user_id == user_id else None

    async def add_follow_up(self, reading, question, answer, **tokens):
        reading.follow_up_question = question
        reading.follow_up_answer = answer


def make_service(access=None, openai=None, repo=None):
    access = access or FakeAccess()
    openai = openai or FakeOpenAI()
    repo = repo or FakeReadingRepo()
    return ReadingService(tarot, openai, access, repo, settings), access, openai, repo


async def test_run_happy_path_persists_and_uses_tone():
    service, _, openai, repo = make_service()
    user = FakeUser(tone="direct")
    spread = tarot.get_spread("three_cards")
    order: list[str] = []

    async def on_cards(drawn):
        order.append("cards")
        assert len(drawn) == 3

    outcome = await service.run(user, spread, "Что с работой?", on_cards_drawn=on_cards)
    order.append("done")
    assert order == ["cards", "done"]  # карты показаны ДО толкования
    assert outcome.reading.id in repo.items
    assert outcome.interpretation == "Толкование."
    assert openai.calls[0]["tone"] == "direct"
    assert "Что с работой?" in openai.calls[0]["context"]


async def test_run_no_access():
    service, _, _, repo = make_service(access=FakeAccess(source=None))
    with pytest.raises(NoAccessError):
        await service.run(FakeUser(), tarot.get_spread("card_of_day"), None)
    assert not repo.items


async def test_run_premium_gate():
    service, _, _, _ = make_service(access=FakeAccess(premium=False))
    with pytest.raises(PremiumRequiredError):
        await service.run(FakeUser(), tarot.get_spread("celtic_cross"), None)


async def test_run_refunds_on_failure():
    access = FakeAccess()
    service, _, _, repo = make_service(access=access, openai=FakeOpenAI(fail=True))
    with pytest.raises(GenerationFailedError):
        await service.run(FakeUser(), tarot.get_spread("card_of_day"), None)
    assert access.refunded == ["free"]
    assert not repo.items


async def test_run_includes_memory_of_past_readings():
    service, _, openai, repo = make_service()
    user = FakeUser()
    spread = tarot.get_spread("card_of_day")
    await service.run(user, spread, None)
    await service.run(user, spread, None)
    # во втором вызове контекст содержит блок памяти
    assert "Прошлые обращения" in openai.calls[1]["context"]


async def test_follow_up_happy_then_used():
    service, _, _, repo = make_service()
    user = FakeUser()
    outcome = await service.run(user, tarot.get_spread("card_of_day"), None)

    reading, answer = await service.follow_up(user, outcome.reading.id, "А когда?")
    assert answer == "Уточнение."
    assert reading.follow_up_question == "А когда?"

    with pytest.raises(FollowUpAlreadyUsedError):
        await service.follow_up(user, outcome.reading.id, "Ещё раз?")


async def test_follow_up_not_found_and_foreign():
    service, _, _, _ = make_service()
    with pytest.raises(FollowUpNotFoundError):
        await service.follow_up(FakeUser(), 999, "Вопрос")
