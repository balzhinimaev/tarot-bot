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


def test_sign_traits_cover_all_signs() -> None:
    from core.personalization import _ZODIAC, SIGN_EMOJI, SIGN_TRAITS

    signs = {name for _, name in _ZODIAC}
    assert set(SIGN_TRAITS) == signs
    assert set(SIGN_EMOJI) == signs
    elements = {el for el, _ in SIGN_TRAITS.values()}
    assert elements == {"огонь", "земля", "воздух", "вода"}


def test_element_pair_all_combinations() -> None:
    from core.personalization import element_pair

    els = ["огонь", "земля", "воздух", "вода"]
    for a in els:
        for b in els:
            image, dynamic = element_pair(a, b)
            assert image and dynamic
    # пара неупорядоченная
    assert element_pair("огонь", "вода") == element_pair("вода", "огонь")


def test_pair_number_and_meanings() -> None:
    from core.personalization import PAIR_NUMBER_MEANINGS, pair_number

    n = pair_number(date(1990, 3, 21), date(1992, 7, 14))
    assert 1 <= n <= 9
    assert set(PAIR_NUMBER_MEANINGS) == set(range(1, 10))
    # симметрия
    assert n == pair_number(date(1992, 7, 14), date(1990, 3, 21))


def test_pythagorean_matrix() -> None:
    from core.personalization import matrix_highlights, pythagorean_matrix

    m = pythagorean_matrix(date(1990, 3, 21))
    assert set(m) == set(range(1, 10))
    assert sum(m.values()) > 0
    # highlights — строка (может быть пустой только теоретически)
    assert isinstance(matrix_highlights(date(1990, 3, 21)), str)


def test_analyze_pair_full() -> None:
    from core.personalization import analyze_pair

    a = analyze_pair("Алекс", date(1990, 3, 21), "Анна", date(1992, 7, 14))
    for fragment in ("Овен", "Рак", "Число пары", "Портрет пары", "огонь", "вода"):
        assert fragment in a.card_html or fragment in a.llm_block
    assert "вплетай точечно" in a.llm_block


def test_analyze_pair_without_user_birth() -> None:
    from core.personalization import analyze_pair

    a = analyze_pair("Алекс", None, "Анна", date(1992, 7, 14))
    assert "Анна" in a.card_html
    assert "совместим" not in a.llm_block.lower()  # без своей даты — только профиль партнёра
    assert "Укажите свою дату рождения" in a.card_html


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
    assert "Знак зодиака: Овен (огонь, кардинальный знак)." in full
    assert "Число жизненного пути: 7 — «мыслитель и исследователь глубин»." in full
    assert "Психоматрица" in full

    birth_only = build_profile_block(None, date(1990, 3, 21), today)
    assert birth_only is not None and "Имя" not in birth_only
