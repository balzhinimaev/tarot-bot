"""Логика таро: колода 78 карт, конфиг раскладов, вытягивание карт,
база знаний карт (lore) и сборка контекста для LLM."""

import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from core.prompts import length_guide

TAROT_DIR = Path(__file__).parent.parent / "tarot"

# Сферы вопроса: срез базы знаний, который попадёт в контекст
DOMAINS = ("general", "love", "career", "money", "spirituality")

DOMAIN_TITLES: dict[str, str] = {
    "general": "общие вопросы",
    "love": "любовь и отношения",
    "career": "работа и карьера",
    "money": "деньги и финансы",
    "spirituality": "духовный путь",
}

# Эвристика определения сферы по стемам слов в вопросе (русский язык).
# Порядок важен: первое совпадение побеждает.
_DOMAIN_STEMS: list[tuple[str, re.Pattern[str]]] = [
    (
        "love",
        re.compile(
            r"любов|отношен|муж|жен[аыуе]|парн|девушк|расста|брак|свадьб|чувств|"
            r"влюб|встреч|партн[её]р|симпат|развод|изме[нр]|ревну|ревно"
        ),
    ),
    (
        "career",
        re.compile(
            r"работ|карьер|началь|коллег|собесед|проект|уволь|должност|"
            r"профес|ваканс|повышен|учеб|экзамен|бизнес"
        ),
    ),
    (
        "money",
        re.compile(r"деньг|денеж|финанс|долг|зарплат|кредит|доход|ипотек|накоплен|инвест|прибыл"),
    ),
    (
        "spirituality",
        re.compile(r"духовн|предназнач|смысл жизни|энерг|карм|миссия|путь души|медитац"),
    ),
]

# Позиции-советы: для них в контекст добавляется «ракурс совета» карты
_ADVICE_POSITION_RE = re.compile(r"совет|итог|карта дня", re.IGNORECASE)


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
    synthesis_hint: str = ""
    # Тематическая группа для витрины кабинета (пусто — без группы)
    category: str = ""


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


@dataclass(frozen=True)
class CardLore:
    """Богатые знания о карте из tarot/card_lore.json (см. scripts/generate_card_lore.py)."""

    imagery: str
    element: str
    astrology: str
    numerology: str
    archetype: str
    shadow: str
    advice_angle: str
    # domains[сфера] = {"upright": ..., "reversed": ...}
    domains: dict[str, dict[str, str]]


def _load_cards() -> dict[str, Card]:
    data = json.loads((TAROT_DIR / "cards.json").read_text(encoding="utf-8"))
    return {c["id"]: Card(**c) for c in data["cards"]}


def _load_spreads() -> dict[str, Spread]:
    data = json.loads((TAROT_DIR / "spreads.json").read_text(encoding="utf-8"))
    return {s["id"]: Spread(**{**s, "positions": tuple(s["positions"])}) for s in data["spreads"]}


def _load_lore() -> dict[str, CardLore]:
    """База знаний карт. Файл может отсутствовать (до генерации) — тогда пусто."""
    path = TAROT_DIR / "card_lore.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {card_id: CardLore(**entry) for card_id, entry in data.items()}


# Тематические расклады с фиксированной сферой (остальные — эвристика по вопросу)
_SPREAD_DOMAINS = {
    "love": "love",
    "career_money": "career",
    "self_discovery": "spirituality",
}


def detect_domain(spread: Spread, question: str | None) -> str:
    """Сфера вопроса: тематический расклад задаёт её сам, иначе эвристика по тексту вопроса."""
    fixed = _SPREAD_DOMAINS.get(spread.id)
    if fixed:
        return fixed
    if question:
        lowered = question.lower()
        for domain, pattern in _DOMAIN_STEMS:
            if pattern.search(lowered):
                return domain
    return "general"


class TarotService:
    def __init__(self) -> None:
        self.cards = _load_cards()
        self.spreads = _load_spreads()
        self.lore = _load_lore()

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

    def restore_drawn(self, cards_json: str) -> list[DrawnCard]:
        """Восстанавливает выпавшие карты из сохранённого JSON; пропускает неизвестные id."""
        drawn = []
        for item in json.loads(cards_json):
            card = self.cards.get(item["card_id"])
            if card is not None:
                drawn.append(
                    DrawnCard(card=card, reversed=item["reversed"], position=item["position"])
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

    def _card_block(self, index: int, dc: DrawnCard, domain: str) -> str:
        """Блок одной карты для контекста: базовые значения + срез lore по сфере."""
        lines = [
            f"{index}. Позиция «{dc.position}»: {dc.card.name_ru} ({dc.card.name_en}), "
            f"{dc.orientation_ru}. Ключевые значения: {dc.meaning}."
        ]
        lore = self.lore.get(dc.card.id)
        if lore is None:
            return "\n".join(lines)
        lines.append(f"   Образ карты: {lore.imagery}")
        lines.append(
            f"   Стихия: {lore.element}. Астрология: {lore.astrology}. "
            f"Нумерология: {lore.numerology}. Архетип: {lore.archetype}."
        )
        domain_slice = lore.domains.get(domain) or lore.domains.get("general") or {}
        orientation_key = "reversed" if dc.reversed else "upright"
        meaning = domain_slice.get(orientation_key)
        if meaning:
            lines.append(f"   В контексте сферы «{DOMAIN_TITLES[domain]}»: {meaning}")
        if dc.reversed and lore.shadow:
            lines.append(f"   Теневая сторона: {lore.shadow}")
        if _ADVICE_POSITION_RE.search(dc.position) and lore.advice_angle:
            lines.append(f"   Ракурс совета этой карты: {lore.advice_angle}")
        return "\n".join(lines)

    def build_llm_context(
        self,
        spread: Spread,
        drawn: list[DrawnCard],
        question: str | None,
        *,
        profile_block: str | None = None,
        memory_block: str | None = None,
        pair_block: str | None = None,
    ) -> str:
        """Собирает контекст для OpenAI: расклад, вопрос, профиль, пара, память, карты."""
        domain = detect_domain(spread, question)
        parts = [f"Тип расклада: {spread.title}.", spread.prompt_hint]
        if spread.synthesis_hint:
            parts.append(f"Как связаны позиции расклада: {spread.synthesis_hint}")
        parts.append(length_guide(spread.num_cards))
        if question:
            parts.append(f"\nВопрос человека: «{question}»")
        else:
            parts.append("\nЧеловек не задал конкретный вопрос — сделай общее толкование.")
        parts.append(f"Сфера вопроса: {DOMAIN_TITLES[domain]}.")
        if profile_block:
            parts.append(f"\n{profile_block}")
        if pair_block:
            parts.append(f"\n{pair_block}")
        if memory_block:
            parts.append(
                "\nПрошлые обращения человека (используй только если они действительно "
                f"перекликаются с текущим вопросом):\n{memory_block}"
            )
        parts.append("\nВыпавшие карты:")
        for i, dc in enumerate(drawn, 1):
            parts.append(self._card_block(i, dc, domain))
        return "\n".join(parts)

    def build_memory_block(
        self,
        past: list[tuple[datetime, str, str | None, str]],
        tz: str,
    ) -> str | None:
        """Сводка прошлых раскладов: (дата, spread_id, вопрос, cards_json) → текст.

        Принимает сырые кортежи, а не ORM-объекты, чтобы не тянуть модели БД в сервис.
        """
        if not past:
            return None
        zone = ZoneInfo(tz)
        lines = []
        for created_at, spread_id, question, cards_json in past:
            spread = self.spreads.get(spread_id)
            title = spread.title if spread else spread_id
            date_str = created_at.astimezone(zone).strftime("%d.%m.%Y")
            card_names = ", ".join(dc.card.name_ru for dc in self.restore_drawn(cards_json))
            q = f" Вопрос: «{question[:100]}»." if question else ""
            lines.append(f"- {date_str}, «{title}».{q} Карты: {card_names}.")
        return "\n".join(lines)
