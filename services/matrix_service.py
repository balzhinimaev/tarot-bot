"""Матрица судьбы и совместимость пары: арифметика по датам рождения.

Позиции матрицы — это арканы 1..22; расшифровки строятся из нашей базы
знаний старших арканов (tarot/card_lore.json + cards.json), поэтому
контент уникальный и совпадает по тону с раскладами. Сервис — чистые
функции без I/O, лор подгружается один раз при импорте.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

_TAROT_DIR = Path(__file__).resolve().parent.parent / "tarot"

# Аркан 22 в матрице — это Шут (major_00), остальные 1..21 совпадают с номерами
_ARCANA_TO_CARD = {n: f"major_{n:02d}" for n in range(1, 22)} | {22: "major_00"}


def _first_sentences(text: str, limit: int = 240) -> str:
    out = ""
    for part in text.replace("!", ".").split("."):
        candidate = f"{out}{part.strip()}. "
        if len(candidate) > limit and out:
            break
        out = candidate
    return out.strip()


def _load_arcana() -> dict[int, dict]:
    lore = json.loads((_TAROT_DIR / "card_lore.json").read_text(encoding="utf-8"))
    cards = {
        c["id"]: c
        for c in json.loads((_TAROT_DIR / "cards.json").read_text(encoding="utf-8"))["cards"]
    }
    out: dict[int, dict] = {}
    for num, cid in _ARCANA_TO_CARD.items():
        entry = lore.get(cid)
        card = cards.get(cid)
        if not entry or not card:
            continue
        domains = entry.get("domains", {})
        out[num] = {
            "num": num,
            "card_id": cid,
            "name": card["name_ru"],
            "archetype": entry.get("archetype", ""),
            "general": _first_sentences(domains.get("general", {}).get("upright", "")),
            "love": _first_sentences(domains.get("love", {}).get("upright", ""), 200),
            "money": _first_sentences(domains.get("money", {}).get("upright", ""), 200),
            "shadow": _first_sentences(entry.get("shadow", ""), 200),
            "advice": entry.get("advice_angle", ""),
        }
    return out


ARCANA: dict[int, dict] = _load_arcana()


def reduce22(n: int) -> int:
    """Сведение числа к аркану 1..22 (сумма цифр, пока не уложимся)."""
    while n > 22:
        n = sum(int(d) for d in str(n))
    return max(n, 1)


def _digits(n: int) -> int:
    return sum(int(d) for d in str(n))


@dataclass(frozen=True)
class MatrixPosition:
    key: str
    title: str
    hint: str
    num: int


def calc_matrix(birth: date) -> list[MatrixPosition]:
    """Базовая октаграмма матрицы судьбы + линии предназначения."""
    a = reduce22(birth.day)
    b = reduce22(birth.month)
    c = reduce22(_digits(birth.year))
    d = reduce22(a + b + c)
    e = reduce22(a + b + c + d)
    f = reduce22(a + b)
    g = reduce22(b + c)
    h = reduce22(c + d)
    i = reduce22(d + a)
    sky = reduce22(b + d)
    earth = reduce22(a + c)
    mission = reduce22(sky + earth)
    return [
        MatrixPosition("a", "Личный аркан", "характер и точка старта", a),
        MatrixPosition("b", "Аркан талантов", "врождённые способности", b),
        MatrixPosition("c", "Кармический аркан", "опыт прошлого, уроки", c),
        MatrixPosition("d", "Аркан рода", "задачи и сила рода", d),
        MatrixPosition("e", "Ядро матрицы", "зона комфорта, суть личности", e),
        MatrixPosition("f", "Родовая линия отца", "наследие по мужской линии", f),
        MatrixPosition("g", "Родовая линия матери", "наследие по женской линии", g),
        MatrixPosition("h", "Теневая линия", "что просится в проработку", h),
        MatrixPosition("i", "Линия опыта", "чем делитесь с миром", i),
        MatrixPosition("sky", "Духовное предназначение", "линия неба", sky),
        MatrixPosition("earth", "Материальное предназначение", "линия земли", earth),
        MatrixPosition("mission", "Общее предназначение", "главный вектор жизни", mission),
    ]


def year_arcana(birth: date, year: int) -> int:
    """Аркан личного года: энергия периода для человека (день+месяц+цифры года)."""
    return reduce22(reduce22(birth.day) + reduce22(birth.month) + _digits(year))


def calc_pair_arcana(birth1: date, birth2: date) -> dict[str, int]:
    """Совместимость: центры обоих партнёров + общий аркан пары."""

    def center(b: date) -> int:
        a = reduce22(b.day)
        m = reduce22(b.month)
        y = reduce22(_digits(b.year))
        return reduce22(a + m + y + reduce22(a + m + y))

    p1 = center(birth1)
    p2 = center(birth2)
    total = _digits(birth1.day) + _digits(birth1.month) + _digits(birth1.year)
    total += _digits(birth2.day) + _digits(birth2.month) + _digits(birth2.year)
    return {"partner1": p1, "partner2": p2, "pair": reduce22(total)}
