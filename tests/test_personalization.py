"""Тесты персонализации: зодиак, число жизни, возраст, профильный блок."""

from datetime import date

from core.personalization import age_years, build_profile_block, life_path_number, zodiac_sign


def test_zodiac_sign_boundaries() -> None:
    assert zodiac_sign(date(1990, 1, 1)) == "Козерог"
    assert zodiac_sign(date(1990, 1, 20)) == "Водолей"
    assert zodiac_sign(date(1990, 3, 21)) == "Овен"
    assert zodiac_sign(date(1990, 12, 22)) == "Козерог"
    assert zodiac_sign(date(1990, 8, 23)) == "Дева"


def test_life_path_number() -> None:
    # 2 + 1 + 0 + 3 + 1 + 9 + 9 + 0 = 25 → 7
    assert life_path_number(date(1990, 3, 21)) == 7
    assert 1 <= life_path_number(date(1987, 12, 29)) <= 9


def test_age_years() -> None:
    today = date(2026, 7, 3)
    assert age_years(date(1990, 7, 3), today) == 36
    assert age_years(date(1990, 7, 4), today) == 35
    assert age_years(date(2027, 1, 1), today) == 0  # будущее — не уходим в минус


def test_build_profile_block() -> None:
    today = date(2026, 7, 3)
    assert build_profile_block(None, None, today) is None

    name_only = build_profile_block("Алекс", None, today)
    assert name_only is not None and "Имя: Алекс." in name_only
    assert "Знак зодиака" not in name_only

    full = build_profile_block("Алекс", date(1990, 3, 21), today)
    assert full is not None
    assert "Имя: Алекс." in full
    assert "Возраст: 36." in full
    assert "Знак зодиака: Овен." in full
    assert "Число жизненного пути: 7." in full

    birth_only = build_profile_block(None, date(1990, 3, 21), today)
    assert birth_only is not None and "Имя" not in birth_only
