"""Тесты чистых функций тизерного гадания: зодиак и число пути."""

from datetime import date

from services.teaser_service import life_path_number, zodiac_sign


def test_zodiac_boundaries():
    assert zodiac_sign(date(1995, 1, 1)) == "Козерог"
    assert zodiac_sign(date(1995, 1, 20)) == "Водолей"
    assert zodiac_sign(date(1995, 3, 21)) == "Овен"
    assert zodiac_sign(date(1995, 7, 23)) == "Лев"
    assert zodiac_sign(date(1995, 12, 22)) == "Козерог"
    assert zodiac_sign(date(1995, 12, 31)) == "Козерог"


def test_life_path_reduces_to_single_digit():
    # 13.06.1990 → 1+3+0+6+1+9+9+0 = 29 → 11 → 2
    assert life_path_number(date(1990, 6, 13)) == 2
    for d in (date(2000, 1, 1), date(1987, 11, 23), date(2010, 5, 5)):
        assert 1 <= life_path_number(d) <= 9
