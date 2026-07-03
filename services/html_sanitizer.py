"""Санитизация HTML из ответов модели для Telegram (parse_mode=HTML).

Модель просят использовать только <b>, <i>, <blockquote>. Всё остальное
экранируется. Несбалансированные теги ломают отправку (Telegram отвечает 400),
поэтому ведём стек: закрывающие теги без пары отбрасываются, незакрытые —
дозакрываются в конце. Заодно вычищаются частые markdown-артефакты.
"""

import html
import re

ALLOWED_TAGS = ("b", "i", "blockquote")

_TAG_RE = re.compile(r"</?(?:b|i|blockquote)>", re.IGNORECASE)
# **жирный** и ###заголовки — модель иногда срывается в markdown вопреки промпту
_MD_BOLD_RE = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_MD_HEADER_RE = re.compile(r"^#{1,6}\s*", re.MULTILINE)


def _strip_markdown(text: str) -> str:
    text = _MD_BOLD_RE.sub(r"<b>\1</b>", text)
    text = _MD_HEADER_RE.sub("", text)
    return text


def sanitize_telegram_html(text: str) -> str:
    """Оставляет только сбалансированные разрешённые теги, экранирует остальное."""
    text = _strip_markdown(text)

    out: list[str] = []
    stack: list[str] = []
    pos = 0
    for match in _TAG_RE.finditer(text):
        out.append(html.escape(text[pos : match.start()]))
        tag = match.group(0)
        name = tag.strip("</>").lower()
        if tag.startswith("</"):
            if stack and stack[-1] == name:
                stack.pop()
                out.append(f"</{name}>")
            # закрывающий без пары — молча отбрасываем
        else:
            stack.append(name)
            out.append(f"<{name}>")
        pos = match.end()
    out.append(html.escape(text[pos:]))
    # незакрытые теги дозакрываем в обратном порядке
    for name in reversed(stack):
        out.append(f"</{name}>")
    return "".join(out).strip()


def strip_html_tags(text: str) -> str:
    """Убирает разрешённые теги (для сводок и повторной подачи в модель)."""
    return _TAG_RE.sub("", text)
