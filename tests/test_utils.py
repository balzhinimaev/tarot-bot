"""Тесты парсинга источника трафика и разбиения длинных сообщений."""

from bot.utils import parse_ref_inviter, parse_start_payload, split_long_message


def test_parse_valid_sources() -> None:
    assert parse_start_payload("yandex_direct") == "yandex_direct"
    assert parse_start_payload("utm-tiktok-june") == "utm-tiktok-june"
    assert parse_start_payload("ref_123456") == "ref_123456"


def test_parse_empty_and_none() -> None:
    assert parse_start_payload(None) is None
    assert parse_start_payload("") is None
    assert parse_start_payload("   ") is None


def test_parse_rejects_invalid_characters() -> None:
    assert parse_start_payload("привет") is None
    assert parse_start_payload("a b") is None
    assert parse_start_payload("<script>") is None
    assert parse_start_payload("x" * 200) is None


def test_parse_ref_inviter() -> None:
    assert parse_ref_inviter("ref_123456") == 123456
    assert parse_ref_inviter("ref_") is None
    assert parse_ref_inviter("ref_abc") is None
    assert parse_ref_inviter("yandex_direct") is None
    assert parse_ref_inviter(None) is None


def test_split_short_message_untouched() -> None:
    assert split_long_message("короткий текст") == ["короткий текст"]


def test_split_long_message_by_paragraphs() -> None:
    paragraph = "абзац " * 100  # ~600 символов
    text = "\n\n".join([paragraph] * 10)
    parts = split_long_message(text, max_length=2000)
    assert len(parts) > 1
    assert all(len(p) <= 2000 for p in parts)
    assert "\n\n".join(parts) == text
