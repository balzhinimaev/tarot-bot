"""Тесты логики таро: колода, вытягивание карт, контекст для LLM v2."""

from services.tarot_service import TarotService, detect_domain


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
        assert spread.synthesis_hint, f"у расклада {spread.id} нет synthesis_hint"


def test_llm_context_includes_question_and_cards() -> None:
    tarot = TarotService()
    spread = tarot.get_spread("three_cards")
    drawn = tarot.draw(spread)
    context = tarot.build_llm_context(spread, drawn, "Что будет с моей работой?")
    assert "Что будет с моей работой?" in context
    for dc in drawn:
        assert dc.card.name_ru in context
        assert dc.position in context


def test_llm_context_without_question() -> None:
    tarot = TarotService()
    spread = tarot.get_spread("card_of_day")
    context = tarot.build_llm_context(spread, tarot.draw(spread), None)
    assert "не задал" in context


def test_llm_context_includes_synthesis_and_length() -> None:
    tarot = TarotService()
    spread = tarot.get_spread("celtic_cross")
    context = tarot.build_llm_context(spread, tarot.draw(spread), None)
    assert "Как связаны позиции расклада" in context
    assert "Ориентир длины" in context


def test_llm_context_profile_and_memory_blocks() -> None:
    tarot = TarotService()
    spread = tarot.get_spread("card_of_day")
    drawn = tarot.draw(spread)
    plain = tarot.build_llm_context(spread, drawn, None)
    assert "О человеке" not in plain
    assert "Прошлые обращения" not in plain

    rich = tarot.build_llm_context(
        spread,
        drawn,
        None,
        profile_block="О человеке: Имя: Алекс.",
        memory_block="- 01.07.2026, «Карта дня». Карты: Шут.",
    )
    assert "О человеке: Имя: Алекс." in rich
    assert "Прошлые обращения" in rich
    assert "Шут" in rich


def test_detect_domain_by_spread_and_stems() -> None:
    tarot = TarotService()
    love_spread = tarot.get_spread("love")
    free = tarot.get_spread("free_question")
    assert detect_domain(love_spread, "как пройдёт собеседование?") == "love"
    assert detect_domain(free, "Как будут развиваться мои отношения с Иваном?") == "love"
    assert detect_domain(free, "Ждёт ли меня повышение на работе?") == "career"
    assert detect_domain(free, "Стоит ли брать кредит на машину?") == "money"
    assert detect_domain(free, "В чём моё предназначение?") == "spirituality"
    assert detect_domain(free, "Что меня ждёт завтра?") == "general"
    assert detect_domain(free, None) == "general"


def test_llm_context_uses_domain_slice_from_lore() -> None:
    """С lore в контекст попадает срез только нужной сферы."""
    from services.tarot_service import DrawnCard

    tarot = TarotService()
    if not tarot.lore:  # база знаний ещё не сгенерирована — нечего проверять
        return
    spread = tarot.get_spread("free_question")
    # Берём карты, у которых lore точно есть (файл может быть сгенерирован частично)
    with_lore = [tarot.cards[cid] for cid in list(tarot.lore.keys())[:3]]
    drawn = [
        DrawnCard(card=c, reversed=False, position=pos)
        for c, pos in zip(with_lore, spread.positions, strict=False)
    ]
    context = tarot.build_llm_context(spread, drawn, "Ждёт ли меня повышение на работе?")
    assert "Сфера вопроса: работа и карьера." in context
    assert "Образ карты:" in context
    assert "работа и карьера»" in context
    assert "любовь и отношения»" not in context


def test_restore_drawn_roundtrip() -> None:
    import json

    tarot = TarotService()
    spread = tarot.get_spread("three_cards")
    drawn = tarot.draw(spread)
    cards_json = json.dumps(
        [{"card_id": c.card.id, "reversed": c.reversed, "position": c.position} for c in drawn]
    )
    restored = tarot.restore_drawn(cards_json)
    assert [(c.card.id, c.reversed, c.position) for c in restored] == [
        (c.card.id, c.reversed, c.position) for c in drawn
    ]
    # неизвестные id молча пропускаются
    assert tarot.restore_drawn('[{"card_id": "nope", "reversed": false, "position": "X"}]') == []


def test_build_memory_block() -> None:
    from datetime import UTC, datetime

    tarot = TarotService()
    assert tarot.build_memory_block([], "Europe/Moscow") is None
    block = tarot.build_memory_block(
        [
            (
                datetime(2026, 7, 1, 12, 0, tzinfo=UTC),
                "three_cards",
                "Что с работой?",
                '[{"card_id": "major_00", "reversed": false, "position": "Прошлое"}]',
            )
        ],
        "Europe/Moscow",
    )
    assert block is not None
    assert "01.07.2026" in block
    assert "Что с работой?" in block
    assert "Шут" in block
