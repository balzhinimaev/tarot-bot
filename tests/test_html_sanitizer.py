"""Тесты санитизации HTML из ответов модели для Telegram."""

from services.html_sanitizer import sanitize_telegram_html, strip_html_tags


def test_plain_text_is_escaped_like_html_escape() -> None:
    assert sanitize_telegram_html("2 < 3 и 5 > 4 & точка") == "2 &lt; 3 и 5 &gt; 4 &amp; точка"


def test_allowed_tags_are_kept() -> None:
    text = "<b>Шут</b> и <i>лёгкость</i>\n<blockquote>цитата</blockquote>"
    assert sanitize_telegram_html(text) == text


def test_disallowed_tags_are_escaped() -> None:
    out = sanitize_telegram_html("<script>alert(1)</script><ul><li>пункт</li></ul>")
    assert "<script>" not in out
    assert "&lt;script&gt;" in out
    assert "&lt;ul&gt;" in out


def test_unbalanced_open_tag_is_closed() -> None:
    out = sanitize_telegram_html("<b>жирный без конца")
    assert out == "<b>жирный без конца</b>"


def test_unbalanced_close_tag_is_dropped() -> None:
    out = sanitize_telegram_html("просто</b> текст</i>")
    assert out == "просто текст"  # закрывающие без пары исчезли


def test_mismatched_nesting_drops_stray_close() -> None:
    out = sanitize_telegram_html("<b>жирный <i>курсив</b></i>")
    # </b> при открытом <i> отброшен, к концу оба тега дозакрыты
    assert out.count("<b>") == out.count("</b>")
    assert out.count("<i>") == out.count("</i>")


def test_markdown_bold_is_converted() -> None:
    assert sanitize_telegram_html("это **важно** сегодня") == "это <b>важно</b> сегодня"


def test_markdown_headers_are_stripped() -> None:
    assert sanitize_telegram_html("### Вывод\nтекст") == "Вывод\nтекст"


def test_case_insensitive_tags() -> None:
    out = sanitize_telegram_html("<B>Жирный</B>")
    assert out == "<b>Жирный</b>"


def test_strip_html_tags() -> None:
    assert strip_html_tags("<b>Шут</b> и <i>всё</i>") == "Шут и всё"
