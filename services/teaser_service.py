"""Тизерное гадание по дате рождения — бесплатная «карта дня» на лендинге.

Тянет одну карту, добавляет лёгкий флавор по дате рождения (знак зодиака и
нумерологическое число пути) и просит у OpenAI короткое тёплое толкование.
Цель — зацепить посетителя и подвести к регистрации, поэтому ответ намеренно
короткий (свой лимит токенов).
"""

from dataclasses import dataclass
from datetime import date

from services.openai_service import OpenAIService
from services.tarot_service import DrawnCard, TarotService

# Границы знаков зодиака: (месяц, день начала) → знак. Знак определяется как
# последний, чья дата начала ≤ заданной (с переносом Козерога через год).
_ZODIAC = [
    ((1, 20), "Водолей"),
    ((2, 19), "Рыбы"),
    ((3, 21), "Овен"),
    ((4, 20), "Телец"),
    ((5, 21), "Близнецы"),
    ((6, 21), "Рак"),
    ((7, 23), "Лев"),
    ((8, 23), "Дева"),
    ((9, 23), "Весы"),
    ((10, 23), "Скорпион"),
    ((11, 22), "Стрелец"),
    ((12, 22), "Козерог"),
]


def zodiac_sign(birth: date) -> str:
    sign = "Козерог"  # до 20 января включительно
    for (month, day), name in _ZODIAC:
        if (birth.month, birth.day) >= (month, day):
            sign = name
    return sign


def life_path_number(birth: date) -> int:
    """Нумерологическое «число жизненного пути»: сумма всех цифр даты до одной."""
    digits = sum(int(ch) for ch in birth.strftime("%Y%m%d"))
    while digits > 9:
        digits = sum(int(ch) for ch in str(digits))
    return digits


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
    ) -> None:
        self.tarot = tarot
        self.openai = openai_service
        self.max_output_tokens = max_output_tokens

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
            context, tone="warm", max_output_tokens=self.max_output_tokens
        )
        return TeaserResult(
            card_name=drawn.card.name_ru,
            reversed=drawn.reversed,
            sign=sign,
            life_path=path,
            text=result.text.strip(),
        )
