"""Логика лендинга: UTM-метки → deep-link payload для /start и фильтр ботов.

Воронка: визит лендинга → клик по CTA (/go) → /start <payload> в боте.
Payload попадает в users.source, поэтому формат согласован с bot/utils.py
(SOURCE_RE: латиница, цифры, дефис, подчёркивание) и лимитом Telegram на
start-параметр — 64 символа.
"""

import re
from dataclasses import dataclass

# Лимит Telegram на длину deep-link параметра /start
MAX_PAYLOAD_LEN = 64
# Префикс источников с лендинга — по нему регистрации атрибуцируются в админке
PAYLOAD_PREFIX = "lp"

_ALLOWED_RE = re.compile(r"[^A-Za-z0-9_-]+")
# Краулеры и превью-боты мессенджеров: их визиты не считаем в аналитике
_BOT_UA_RE = re.compile(
    r"bot|crawl|spider|preview|fetch|scrape|curl|wget|externalhit|vkshare|whatsapp",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class UtmTags:
    source: str | None = None
    medium: str | None = None
    campaign: str | None = None
    content: str | None = None


def _sanitize(value: str | None, max_len: int = 19) -> str:
    """Оставляет только допустимые для deep-link символы, режет по длине."""
    if not value:
        return ""
    return _ALLOWED_RE.sub("", value.strip())[:max_len]


def build_start_payload(utm: UtmTags) -> str:
    """Собирает deep-link payload вида lp-<source>-<medium>-<campaign>.

    Без UTM-меток возвращает просто "lp" — органический переход с лендинга.
    Результат всегда проходит SOURCE_RE бота и укладывается в 64 символа.
    """
    parts = [
        p for p in (_sanitize(utm.source), _sanitize(utm.medium), _sanitize(utm.campaign)) if p
    ]
    if not parts:
        return PAYLOAD_PREFIX
    return "-".join([PAYLOAD_PREFIX, *parts])[:MAX_PAYLOAD_LEN]


def is_bot_user_agent(user_agent: str | None) -> bool:
    """True для краулеров/превью (TelegramBot, Googlebot, facebookexternalhit...)."""
    if not user_agent:
        return False
    return _BOT_UA_RE.search(user_agent) is not None
