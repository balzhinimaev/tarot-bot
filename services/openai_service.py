"""Сервис генерации толкований через OpenAI Responses API.

Считает токены и стоимость каждого запроса, делает ретраи при сбоях.
"""

import asyncio
from dataclasses import dataclass

from openai import APIConnectionError, APITimeoutError, AsyncOpenAI, RateLimitError

from core.config import TONE_PROMPTS, Settings
from core.logging import get_logger

logger = get_logger(__name__)

# Сбои, после которых имеет смысл повторить запрос
RETRIABLE_ERRORS = (RateLimitError, APITimeoutError, APIConnectionError)
MAX_RETRIES = 3


@dataclass(frozen=True)
class InterpretationResult:
    text: str
    input_tokens: int
    output_tokens: int
    cost_usd: float


class OpenAIService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = AsyncOpenAI(
            api_key=settings.openai_api_key,
            timeout=settings.openai_timeout,
            max_retries=0,  # ретраи делаем сами, чтобы логировать каждый
        )

    def _calc_cost(self, input_tokens: int, output_tokens: int) -> float:
        s = self.settings
        return (
            input_tokens * s.openai_price_input_per_1m
            + output_tokens * s.openai_price_output_per_1m
        ) / 1_000_000

    async def interpret(
        self,
        reading_context: str,
        tone: str,
        max_output_tokens: int | None = None,
    ) -> InterpretationResult:
        """Генерирует толкование расклада. Бросает исключение после исчерпания ретраев.

        max_output_tokens переопределяет лимит из настроек — нужно для коротких
        тизерных гаданий, чтобы держать стоимость низкой.
        """
        instructions = (
            f"{self.settings.tarot_system_prompt}\n\n"
            f"{TONE_PROMPTS.get(tone, TONE_PROMPTS['warm'])}"
        )
        output_token_limit = max_output_tokens or self.settings.openai_max_output_tokens

        last_error: Exception | None = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = await self.client.responses.create(  # type: ignore[call-overload]
                    model=self.settings.openai_model,
                    instructions=instructions,
                    input=reading_context,
                    max_output_tokens=output_token_limit,
                    reasoning={"effort": self.settings.openai_reasoning_effort},
                )
                # Ответ оборвался по лимиту токенов или пуст — толкования по сути нет
                if response.status == "incomplete" or not response.output_text.strip():
                    raise RuntimeError(
                        f"incomplete_response: status={response.status}, "
                        f"text_len={len(response.output_text)}"
                    )
                input_tokens = response.usage.input_tokens if response.usage else 0
                output_tokens = response.usage.output_tokens if response.usage else 0
                cost = self._calc_cost(input_tokens, output_tokens)
                logger.info(
                    "openai_request_ok",
                    model=self.settings.openai_model,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cost_usd=round(cost, 6),
                    attempt=attempt,
                )
                return InterpretationResult(
                    text=response.output_text,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cost_usd=cost,
                )
            except RETRIABLE_ERRORS as e:
                last_error = e
                logger.warning("openai_request_retry", attempt=attempt, error=type(e).__name__)
                if attempt < MAX_RETRIES:
                    # Экспоненциальная пауза: 1с, 2с
                    await asyncio.sleep(2 ** (attempt - 1))

        assert last_error is not None
        logger.error("openai_request_failed", error=type(last_error).__name__)
        raise last_error
