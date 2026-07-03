"""Персонализация раскладов: зодиак, нумерология, профильный блок для промпта.

Хелперы zodiac_sign/life_path_number перенесены из services/teaser_service.py —
теперь их используют и тизер, и основной пайплайн раскладов.
"""

from datetime import date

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


def age_years(birth: date, today: date) -> int:
    years = today.year - birth.year
    if (today.month, today.day) < (birth.month, birth.day):
        years -= 1
    return max(years, 0)


def build_profile_block(
    display_name: str | None,
    birth_date: date | None,
    today: date,
) -> str | None:
    """Абзац о человеке для контекста расклада. None, если данных нет."""
    if not display_name and not birth_date:
        return None
    parts: list[str] = []
    if display_name:
        parts.append(f"Имя: {display_name}.")
    if birth_date:
        parts.append(
            f"Возраст: {age_years(birth_date, today)}. "
            f"Знак зодиака: {zodiac_sign(birth_date)}. "
            f"Число жизненного пути: {life_path_number(birth_date)}."
        )
    return "О человеке: " + " ".join(parts)
