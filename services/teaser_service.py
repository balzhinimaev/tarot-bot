"""Тизерное гадание по дате рождения — бесплатная «карта дня» на лендинге.

Тянет одну карту, добавляет лёгкий флавор по дате рождения (знак зодиака и
нумерологическое число пути) и просит у OpenAI короткое тёплое толкование.
Цель — зацепить посетителя и подвести к регистрации, поэтому ответ намеренно
короткий (свой лимит токенов).
"""

from dataclasses import dataclass
from datetime import date

from core.personalization import life_path_number, zodiac_sign
from services.openai_service import OpenAIService
from services.tarot_service import DrawnCard, TarotService


@dataclass(frozen=True)
class TeaserResult:
    card_name: str
    reversed: bool
    sign: str
    life_path: int
    text: str


class TeaserService:
    def __init__(
        self,
        tarot: TarotService,
        openai_service: OpenAIService,
        max_output_tokens: int,
        reasoning_effort: str = "minimal",
    ) -> None:
        self.tarot = tarot
        self.openai = openai_service
        self.max_output_tokens = max_output_tokens
        # Тизер — короткий и дешёвый, глубокое рассуждение основного пайплайна не нужно
        self.reasoning_effort = reasoning_effort

    def _build_context(self, drawn: DrawnCard, birth: date, sign: str, path: int) -> str:
        return (
            "Это короткое бесплатное гадание-знакомство по дате рождения на сайте. "
            "Человек ещё не зарегистрирован. Сделай тёплое, личное и интригующее "
            "мини-толкование на сегодня в 3–4 предложениях, обращаясь на «вы». "
            "Свяжи выпавшую карту со знаком зодиака и числом пути, мягко намекни, "
            "что полноценный расклад раскроет картину глубже. Без списков и заголовков.\n\n"
            f"Дата рождения: {birth.strftime('%d.%m.%Y')}. "
            f"Знак зодиака: {sign}. Число жизненного пути: {path}.\n"
            f"Выпавшая карта: {drawn.card.name_ru} ({drawn.card.name_en}), "
            f"{drawn.orientation_ru}. Канонические значения: {drawn.meaning}."
        )

    async def reading(self, birth: date) -> TeaserResult:
        sign = zodiac_sign(birth)
        path = life_path_number(birth)
        spread = self.tarot.get_spread("card_of_day")
        drawn = self.tarot.draw(spread)[0]
        context = self._build_context(drawn, birth, sign, path)
        result = await self.openai.interpret(
            context,
            tone="warm",
            max_output_tokens=self.max_output_tokens,
            reasoning_effort=self.reasoning_effort,
        )
        return TeaserResult(
            card_name=drawn.card.name_ru,
            reversed=drawn.reversed,
            sign=sign,
            life_path=path,
            text=result.text.strip(),
        )
