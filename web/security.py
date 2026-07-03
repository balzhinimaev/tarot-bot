"""Безопасность веба без внешних зависимостей: подпись cookie (HMAC) и реальный IP.

Подписанные cookie защищают от подделки клиентом: значение `<data>.<sig>`, где
sig = HMAC-SHA256(secret, data). Так помечаем «устройство уже гадало» и храним
идентификатор сессии — подменить или подделать без секрета нельзя.
"""

import base64
import hashlib
import hmac

from fastapi import Request


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _signature(data: str, secret: str) -> str:
    digest = hmac.new(secret.encode(), data.encode(), hashlib.sha256).digest()
    return _b64(digest)


def sign_value(value: str, secret: str) -> str:
    """Возвращает подписанную строку вида <payload>.<sig> для записи в cookie."""
    payload = _b64(value.encode())
    return f"{payload}.{_signature(payload, secret)}"


def unsign_value(signed: str | None, secret: str) -> str | None:
    """Проверяет подпись и возвращает исходное значение либо None при подделке."""
    if not signed or "." not in signed:
        return None
    payload, _, sig = signed.partition(".")
    expected = _signature(payload, secret)
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        return _unb64(payload).decode()
    except (ValueError, UnicodeDecodeError):
        return None


def get_client_ip(request: Request) -> str:
    """Реальный IP клиента. uvicorn запущен с --proxy-headers, поэтому
    request.client.host уже учитывает X-Forwarded-For от nginx. Берём первый
    адрес из заголовка напрямую как подстраховку."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
