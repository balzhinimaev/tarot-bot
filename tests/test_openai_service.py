"""Тесты OpenAIService: плам-бинг effort/лимитов, incomplete, ретраи, стоимость."""

import os

os.environ.setdefault("BOT_TOKEN", "42:TEST")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

from dataclasses import dataclass, field  # noqa: E402

import pytest  # noqa: E402
from openai import APITimeoutError  # noqa: E402

from core.config import get_settings  # noqa: E402
from core.prompts import FOLLOW_UP_SYSTEM_PROMPT  # noqa: E402
from services.openai_service import OpenAIService  # noqa: E402

settings = get_settings()


@dataclass
class FakeUsage:
    input_tokens: int = 1000
    output_tokens: int = 2000


@dataclass
class FakeResponse:
    output_text: str = "Толкование."
    status: str = "completed"
    usage: FakeUsage = field(default_factory=FakeUsage)


class FakeResponses:
    """Заглушка client.responses: запоминает kwargs, отдаёт заготовленные ответы."""

    def __init__(self, results: list[object]) -> None:
        self.results = results
        self.calls: list[dict] = []

    async def create(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def make_service(results: list[object]) -> tuple[OpenAIService, FakeResponses]:
    service = OpenAIService(settings)
    fake = FakeResponses(results)
    # свойство read-only с точки зрения типов — подменяем через object.__setattr__
    object.__setattr__(service.client, "responses", fake)
    return service, fake


@pytest.mark.asyncio
async def test_interpret_uses_settings_effort_and_counts_cost() -> None:
    service, fake = make_service([FakeResponse()])
    result = await service.interpret("контекст", tone="warm")
    call = fake.calls[0]
    assert call["reasoning"] == {"effort": settings.openai_reasoning_effort}
    assert call["max_output_tokens"] == settings.openai_max_output_tokens
    assert "контекст" in call["input"]
    expected_cost = (
        1000 * settings.openai_price_input_per_1m + 2000 * settings.openai_price_output_per_1m
    ) / 1_000_000
    assert result.cost_usd == pytest.approx(expected_cost)


@pytest.mark.asyncio
async def test_interpret_effort_override_for_teaser() -> None:
    service, fake = make_service([FakeResponse()])
    await service.interpret("т", tone="warm", max_output_tokens=700, reasoning_effort="minimal")
    call = fake.calls[0]
    assert call["reasoning"] == {"effort": "minimal"}
    assert call["max_output_tokens"] == 700


@pytest.mark.asyncio
async def test_incomplete_response_raises() -> None:
    service, _ = make_service([FakeResponse(status="incomplete")])
    with pytest.raises(RuntimeError, match="incomplete_response"):
        await service.interpret("контекст", tone="warm")


@pytest.mark.asyncio
async def test_retry_on_timeout_then_success(monkeypatch: pytest.MonkeyPatch) -> None:
    import services.openai_service as mod

    async def no_sleep(_: float) -> None:
        pass

    monkeypatch.setattr(mod.asyncio, "sleep", no_sleep)
    service, fake = make_service([APITimeoutError(request=None), FakeResponse()])  # type: ignore[arg-type]
    result = await service.interpret("контекст", tone="warm")
    assert result.text == "Толкование."
    assert len(fake.calls) == 2


@pytest.mark.asyncio
async def test_follow_up_builds_instructions_and_input() -> None:
    service, fake = make_service([FakeResponse(output_text="Уточняю.")])
    result = await service.follow_up(
        "исходный контекст", "<b>толкование</b>", "а когда?", tone="direct"
    )
    call = fake.calls[0]
    assert str(call["instructions"]).startswith(FOLLOW_UP_SYSTEM_PROMPT.split("\n")[0])
    assert "исходный контекст" in str(call["input"])
    assert "толкование" in str(call["input"])
    assert "<b>" not in str(call["input"])  # теги вычищены перед повторной подачей
    assert "а когда?" in str(call["input"])
    assert call["max_output_tokens"] == settings.openai_followup_max_output_tokens
    assert result.text == "Уточняю."
