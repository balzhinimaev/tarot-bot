"""Тесты логики таро: колода, вытягивание карт, контекст для LLM."""

from services.tarot_service import TarotService


def test_deck_has_78_unique_cards() -> None:
    tarot = TarotService()
    assert len(tarot.cards) == 78
    majors = [c for c in tarot.cards.values() if c.arcana == "major"]
    minors = [c for c in tarot.cards.values() if c.arcana == "minor"]
    assert len(majors) == 22
    assert len(minors) == 56
    for suit in ("wands", "cups", "swords", "pentacles"):
        assert len([c for c in minors if c.suit == suit]) == 14


def test_every_card_has_meanings() -> None:
    tarot = TarotService()
    for card in tarot.cards.values():
        assert card.name_ru and card.name_en
        assert card.upright and card.reversed


def test_draw_no_duplicates_and_correct_positions() -> None:
    tarot = TarotService()
    spread = tarot.get_spread("celtic_cross")  # самый большой расклад — 10 карт
    for _ in range(50):  # повторяем: вытягивание случайное
        drawn = tarot.draw(spread)
        assert len(drawn) == spread.num_cards == 10
        card_ids = [dc.card.id for dc in drawn]
        assert len(set(card_ids)) == len(card_ids), "карты в раскладе не должны повторяться"
        assert [dc.position for dc in drawn] == list(spread.positions)


def test_draw_produces_both_orientations() -> None:
    tarot = TarotService()
    spread = tarot.get_spread("celtic_cross")
    orientations: set[bool] = set()
    for _ in range(30):
        orientations.update(dc.reversed for dc in tarot.draw(spread))
    assert orientations == {True, False}


def test_spreads_config_is_consistent() -> None:
    tarot = TarotService()
    assert len(tarot.spreads) >= 7
    for spread in tarot.spreads.values():
        assert spread.num_cards == len(spread.positions)
        assert spread.question_mode in ("none", "optional", "required")


def test_llm_context_includes_question_and_cards() -> None:
    tarot = TarotService()
    spread = tarot.get_spread("three_cards")
    drawn = tarot.draw(spread)
    context = TarotService.build_llm_context(spread, drawn, "Что будет с моей работой?")
    assert "Что будет с моей работой?" in context
    for dc in drawn:
        assert dc.card.name_ru in context
        assert dc.position in context


def test_llm_context_without_question() -> None:
    tarot = TarotService()
    spread = tarot.get_spread("card_of_day")
    context = TarotService.build_llm_context(spread, tarot.draw(spread), None)
    assert "не задал" in context
