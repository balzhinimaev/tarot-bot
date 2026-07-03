"""Логика таро: колода 78 карт, конфиг раскладов, вытягивание карт."""

import json
import secrets
from dataclasses import dataclass
from pathlib import Path

TAROT_DIR = Path(__file__).parent.parent / "tarot"


@dataclass(frozen=True)
class Card:
    id: str
    name_ru: str
    name_en: str
    arcana: str  # major | minor
    suit: str | None  # wands | cups | swords | pentacles | None
    upright: str
    reversed: str
    image_path: str | None


@dataclass(frozen=True)
class Spread:
    id: str
    title: str
    emoji: str
    description: str
    num_cards: int
    positions: tuple[str, ...]
    question_mode: str  # none | optional | required
    premium: bool
    prompt_hint: str


@dataclass(frozen=True)
class DrawnCard:
    card: Card
    reversed: bool
    position: str

    @property
    def orientation_ru(self) -> str:
        return "перевёрнутое положение" if self.reversed else "прямое положение"

    @property
    def meaning(self) -> str:
        return self.card.reversed if self.reversed else self.card.upright


def _load_cards() -> dict[str, Card]:
    data = json.loads((TAROT_DIR / "cards.json").read_text(encoding="utf-8"))
    return {c["id"]: Card(**c) for c in data["cards"]}


def _load_spreads() -> dict[str, Spread]:
    data = json.loads((TAROT_DIR / "spreads.json").read_text(encoding="utf-8"))
    return {s["id"]: Spread(**{**s, "positions": tuple(s["positions"])}) for s in data["spreads"]}


class TarotService:
    def __init__(self) -> None:
        self.cards = _load_cards()
        self.spreads = _load_spreads()

    def get_spread(self, spread_id: str) -> Spread:
        return self.spreads[spread_id]

    def draw(self, spread: Spread) -> list[DrawnCard]:
        """Тянет нужное число карт без повторов, со случайным положением.

        Используется криптографический ГСЧ (secrets) — «честная» случайность.
        """
        deck = list(self.cards.values())
        drawn: list[DrawnCard] = []
        for position in spread.positions:
            index = secrets.randbelow(len(deck))
            card = deck.pop(index)
            drawn.append(
                DrawnCard(card=card, reversed=secrets.randbelow(2) == 1, position=position)
            )
        return drawn

    @staticmethod
    def format_drawn_cards(drawn: list[DrawnCard]) -> str:
        """Текстовое представление выпавших карт для сообщения пользователю."""
        lines = []
        for dc in drawn:
            arrow = "🔻" if dc.reversed else "🔸"
            lines.append(f"{arrow} <b>{dc.position}:</b> {dc.card.name_ru} ({dc.orientation_ru})")
        return "\n".join(lines)

    @staticmethod
    def build_llm_context(spread: Spread, drawn: list[DrawnCard], question: str | None) -> str:
        """Собирает контекст для OpenAI: вопрос, позиции, карты и канонические значения."""
        parts = [f"Тип расклада: {spread.title}.", spread.prompt_hint]
        if question:
            parts.append(f"Вопрос человека: «{question}»")
        else:
            parts.append("Человек не задал конкретный вопрос — сделай общее толкование.")
        parts.append("\nВыпавшие карты:")
        for i, dc in enumerate(drawn, 1):
            parts.append(
                f"{i}. Позиция «{dc.position}»: {dc.card.name_ru} ({dc.card.name_en}), "
                f"{dc.orientation_ru}. Канонические значения: {dc.meaning}."
            )
        return "\n".join(parts)
