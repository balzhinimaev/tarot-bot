"""Персонализация раскладов: зодиак, нумерология, профильный блок для промпта,
астро-нумерологический «портрет пары» для раскладов на отношения.

Всё считается детерминированными формулами (без LLM): стихии и кресты знаков,
совместимость стихий, числа жизненного пути и число пары, психоматрица Пифагора.
"""

from dataclasses import dataclass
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
        sign = zodiac_sign(birth_date)
        element, quality = SIGN_TRAITS[sign]
        path = life_path_number(birth_date)
        parts.append(
            f"Возраст: {age_years(birth_date, today)}. "
            f"Знак зодиака: {sign} ({element}, {quality} знак). "
            f"Число жизненного пути: {path} — «{LIFE_PATH_ARCHETYPES[path]}»."
        )
        highlights = matrix_highlights(birth_date)
        if highlights:
            parts.append(f"Психоматрица (по дате рождения): {highlights}.")
    return "О человеке: " + " ".join(parts)


# ---------------------------------------------------------------------------
# Астрология знаков: стихии, кресты, эмодзи
# ---------------------------------------------------------------------------

# знак → (стихия, качество/крест)
SIGN_TRAITS: dict[str, tuple[str, str]] = {
    "Овен": ("огонь", "кардинальный"),
    "Телец": ("земля", "фиксированный"),
    "Близнецы": ("воздух", "мутабельный"),
    "Рак": ("вода", "кардинальный"),
    "Лев": ("огонь", "фиксированный"),
    "Дева": ("земля", "мутабельный"),
    "Весы": ("воздух", "кардинальный"),
    "Скорпион": ("вода", "фиксированный"),
    "Стрелец": ("огонь", "мутабельный"),
    "Козерог": ("земля", "кардинальный"),
    "Водолей": ("воздух", "фиксированный"),
    "Рыбы": ("вода", "мутабельный"),
}

SIGN_EMOJI: dict[str, str] = {
    "Овен": "♈", "Телец": "♉", "Близнецы": "♊", "Рак": "♋",
    "Лев": "♌", "Дева": "♍", "Весы": "♎", "Скорпион": "♏",
    "Стрелец": "♐", "Козерог": "♑", "Водолей": "♒", "Рыбы": "♓",
}  # fmt: skip

# Совместимость стихий: неупорядоченная пара → образ и суть динамики
_ELEMENT_PAIRS: dict[frozenset[str], tuple[str, str]] = {
    frozenset(["огонь"]): (
        "двойное пламя",
        "страсть, скорость и взаимное усиление; главный вопрос пары — кто уступает первым",
    ),
    frozenset(["огонь", "воздух"]): (
        "ветер и пламя",
        "воздух раздувает огонь: вдохновляют и разгоняют друг друга, союз движения и идей",
    ),
    frozenset(["огонь", "вода"]): (
        "пар",
        "сильное притяжение противоположностей: эмоции то гасят пламя, то закаляют его — "
        "паре важно беречь границы друг друга",
    ),
    frozenset(["огонь", "земля"]): (
        "очаг",
        "огонь согревает землю, земля даёт огню форму; трение возникает вокруг темпа — "
        "страсти нужно движение, стабильности — опора",
    ),
    frozenset(["земля"]): (
        "крепость",
        "надёжность, быт и общие планы; сила пары — фундамент, риск — застрять в рутине",
    ),
    frozenset(["земля", "воздух"]): (
        "ветер над полем",
        "земле нужна конкретика, воздуху — свобода; союз держится на договорённостях "
        "и уважении к разности скоростей",
    ),
    frozenset(["земля", "вода"]): (
        "сад",
        "вода питает землю, земля даёт воде русло: пара взаимного выращивания и глубокой опоры",
    ),
    frozenset(["воздух"]): (
        "два ветра",
        "лёгкость, разговоры и общие интересы; паре важно приземляться — иначе глубина ускользает",
    ),
    frozenset(["воздух", "вода"]): (
        "туман",
        "тонкая чувствительность и богатое воображение; главный риск — недосказанность, "
        "лечится только прямыми словами",
    ),
    frozenset(["вода"]): (
        "океан",
        "глубинное чувствование без слов; паре важно не утонуть в эмоциях друг друга "
        "и оставлять берег каждому",
    ),
}


def element_pair(el1: str, el2: str) -> tuple[str, str]:
    """(образ, описание динамики) для пары стихий."""
    return _ELEMENT_PAIRS[frozenset([el1, el2])]


# ---------------------------------------------------------------------------
# Нумерология: архетипы чисел, число пары, психоматрица Пифагора
# ---------------------------------------------------------------------------

LIFE_PATH_ARCHETYPES: dict[int, str] = {
    1: "лидер и первопроходец",
    2: "дипломат и чуткий партнёр",
    3: "творец и вдохновитель",
    4: "строитель и опора",
    5: "искатель свободы",
    6: "хранитель дома и гармонии",
    7: "мыслитель и исследователь глубин",
    8: "управленец и мастер материи",
    9: "наставник и завершитель циклов",
}

PAIR_NUMBER_MEANINGS: dict[int, str] = {
    1: "союз нового начала: паре суждено вместе начинать и вести — важно не соперничать за руль",
    2: "союз взаимности: чуткость, отражение друг друга; сила пары — в мягких договорённостях",
    3: "союз творчества и лёгкости: вместе играется и придумывается; беречь от несерьёзности",
    4: "союз строительства: дом, планы, фундамент; главное — не забыть про праздник",
    5: "союз свободы и перемен: паре нужны дорога и новизна, рутина для неё — яд",
    6: "союз заботы и семьи: самое «домашнее» из чисел — тепло, ответственность друг за друга",
    7: "союз глубины: двое исследуют жизнь и друг друга; паре нужны тишина и доверие",
    8: "союз амбиций: вместе строится большое и материальное; беречь чувства от «дел»",
    9: "союз мудрости: пара учит и отпускает, завершает старое; много отдаёт другим",
}


def birth_day_number(birth: date) -> int:
    """Число дня рождения (день месяца, редуцированный до 1–9)."""
    n = birth.day
    while n > 9:
        n = sum(int(ch) for ch in str(n))
    return n


def pair_number(birth1: date, birth2: date) -> int:
    """«Число пары»: сумма чисел пути обоих, редуцированная до одной цифры."""
    total = life_path_number(birth1) + life_path_number(birth2)
    while total > 9:
        total = sum(int(ch) for ch in str(total))
    return total


# Значения линий психоматрицы (цифра → за что отвечает)
_MATRIX_MEANINGS: dict[int, str] = {
    1: "воля и характер",
    2: "энергия и контакт",
    3: "интерес к знаниям",
    4: "здоровье и телесность",
    5: "логика и интуиция",
    6: "склонность к труду",
    7: "везение и тонкий мир",
    8: "чувство долга и доброта",
    9: "память и ум",
}


def pythagorean_matrix(birth: date) -> dict[int, int]:
    """Психоматрица Пифагора: сколько раз каждая цифра 1–9 встречается
    в дате рождения и четырёх рабочих числах."""
    digits = birth.strftime("%d%m%Y")
    first = sum(int(ch) for ch in digits)
    second = first if first <= 9 else sum(int(ch) for ch in str(first))
    third = first - 2 * int(digits[0])
    third = abs(third)
    fourth = third if third <= 9 else sum(int(ch) for ch in str(third))
    all_digits = digits + str(first) + str(second) + str(third) + str(fourth)
    return {d: all_digits.count(str(d)) for d in range(1, 10)}


def matrix_highlights(birth: date) -> str:
    """2–3 самых выраженных линии психоматрицы и одна «западающая» — компактно."""
    matrix = pythagorean_matrix(birth)
    strong = sorted(
        ((d, c) for d, c in matrix.items() if c >= 3), key=lambda x: x[1], reverse=True
    )[:2]
    missing = [d for d, c in matrix.items() if c == 0][:1]
    parts = []
    if strong:
        parts.append("выражены " + ", ".join(f"{_MATRIX_MEANINGS[d]} ({d}×{c})" for d, c in strong))
    if missing:
        parts.append(f"западает {_MATRIX_MEANINGS[missing[0]]}")
    return "; ".join(parts)


# ---------------------------------------------------------------------------
# Портрет пары для раскладов на отношения
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PairAnalysis:
    """Результат астро-нумерологического разбора пары.

    llm_block — компактный блок для контекста модели;
    card_html — карточка для показа человеку (HTML-теги b/i, безопасно
    и для Telegram, и для веба).
    """

    llm_block: str
    card_html: str


def _person_line(name: str | None, birth: date) -> tuple[str, str, str, int]:
    sign = zodiac_sign(birth)
    element, quality = SIGN_TRAITS[sign]
    path = life_path_number(birth)
    who = name or "Второй человек"
    return who, sign, element, path


def analyze_pair(
    user_name: str | None,
    user_birth: date | None,
    partner_name: str | None,
    partner_birth: date,
) -> PairAnalysis:
    """Портрет пары. Если дата рождения самого человека неизвестна —
    строится профиль только партнёра (без совместимости)."""
    p_who, p_sign, p_element, p_path = _person_line(partner_name, partner_birth)
    p_arch = LIFE_PATH_ARCHETYPES[p_path]

    if user_birth is None:
        llm_block = (
            "О втором человеке в вопросе (используй точечно, где резонирует с картами): "
            f"{p_who}: {p_sign} ({p_element}), число пути {p_path} — «{p_arch}»."
        )
        card_html = (
            "💞 <b>Второй человек в раскладе</b>\n"
            f"{SIGN_EMOJI[p_sign]} {p_who} — {p_sign} · {p_element} · число пути {p_path}\n"
            f"<i>{p_arch.capitalize()}.</i>\n"
            "✨ <i>Укажите свою дату рождения в профиле — и карты увидят вас двоих.</i>"
        )
        return PairAnalysis(llm_block=llm_block, card_html=card_html)

    u_who, u_sign, u_element, u_path = _person_line(user_name, user_birth)
    u_arch = LIFE_PATH_ARCHETYPES[u_path]
    image, dynamic = element_pair(u_element, p_element)
    pnum = pair_number(user_birth, partner_birth)
    pmeaning = PAIR_NUMBER_MEANINGS[pnum]

    llm_block = (
        "О паре (астро-нумерологические соответствия — вплетай точечно, "
        "только там, где они резонируют с выпавшими картами):\n"
        f"- {u_who}: {u_sign} ({u_element}, {SIGN_TRAITS[u_sign][1]} знак), "
        f"число пути {u_path} — «{u_arch}».\n"
        f"- {p_who}: {p_sign} ({p_element}, {SIGN_TRAITS[p_sign][1]} знак), "
        f"число пути {p_path} — «{p_arch}».\n"
        f"- Стихии пары: {u_element} + {p_element} — «{image}»: {dynamic}.\n"
        f"- Число пары: {pnum} — {pmeaning}."
    )
    card_html = (
        "💞 <b>Портрет пары</b>\n"
        f"{SIGN_EMOJI[u_sign]} {u_who} — {u_sign} · {u_element} · путь {u_path}\n"
        f"{SIGN_EMOJI[p_sign]} {p_who} — {p_sign} · {p_element} · путь {p_path}\n"
        f"<i>«{image.capitalize()}» — {dynamic}.</i>\n"
        f"✨ Число пары: <b>{pnum}</b> — <i>{pmeaning}</i>"
    )
    return PairAnalysis(llm_block=llm_block, card_html=card_html)
