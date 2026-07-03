"""Тесты базы знаний карт (tarot/card_lore.json)."""

from pathlib import Path

import pytest

from services.tarot_service import DOMAINS, TAROT_DIR, TarotService

LORE_PATH = TAROT_DIR / "card_lore.json"

pytestmark = pytest.mark.skipif(not LORE_PATH.exists(), reason="card_lore.json ещё не сгенерирован")


def test_lore_covers_all_78_cards() -> None:
    tarot = TarotService()
    assert set(tarot.lore.keys()) == set(tarot.cards.keys())


def test_lore_entries_are_complete() -> None:
    tarot = TarotService()
    for card_id, lore in tarot.lore.items():
        assert len(lore.imagery) >= 50, f"{card_id}: слишком короткий imagery"
        assert lore.element and lore.astrology and lore.numerology and lore.archetype
        assert len(lore.shadow) >= 20, f"{card_id}: слишком короткий shadow"
        assert lore.advice_angle
        for domain in DOMAINS:
            assert domain in lore.domains, f"{card_id}: нет сферы {domain}"
            slice_ = lore.domains[domain]
            assert len(slice_.get("upright", "")) >= 30, f"{card_id}/{domain}: upright"
            assert len(slice_.get("reversed", "")) >= 30, f"{card_id}/{domain}: reversed"


def test_lore_file_size_is_sane() -> None:
    size = Path(LORE_PATH).stat().st_size
    assert 50_000 < size < 1_000_000, f"подозрительный размер card_lore.json: {size}"


def test_missing_lore_falls_back_gracefully() -> None:
    """Карта без lore не ломает контекст — остаётся строка ключевых слов."""
    tarot = TarotService()
    tarot.lore = {}  # симулируем отсутствие базы
    spread = tarot.get_spread("card_of_day")
    context = tarot.build_llm_context(spread, tarot.draw(spread), None)
    assert "Ключевые значения:" in context
    assert "Образ карты:" not in context
