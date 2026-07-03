"""Авторизация на сайте: телефон + SMS-код, серверные сессии в Redis.

Код подтверждения и счётчики анти-абьюза живут в Redis с TTL. Сессия — случайный
токен в Redis, в cookie кладётся его HMAC-подписанная форма (web/security.py), так
что украсть/подделать сессию без секрета нельзя.
"""

import re
import secrets
from typing import Annotated

from fastapi import Depends, Request
from redis.asyncio import Redis

from core.config import Settings
from core.logging import get_logger
from db.models import WebUser
from db.repositories import WebUserRepository
from services.sms_service import SmsSender
from web.security import get_client_ip, sign_value, unsign_value

logger = get_logger(__name__)

SESSION_COOKIE = "arcana_session"
_DIGITS = re.compile(r"\D")


class RateLimited(Exception):
    """Слишком много запросов кода с телефона или IP."""


def normalize_phone(raw: str) -> str | None:
    """Приводит российский номер к виду 7XXXXXXXXXX. None — номер не распознан."""
    digits = _DIGITS.sub("", raw or "")
    if len(digits) == 11 and digits[0] in {"7", "8"}:
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    else:
        return None
    return digits


def _generate_code(length: int) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


class AuthService:
    def __init__(self, redis: Redis, settings: Settings, sms_sender: SmsSender) -> None:
        self.redis = redis
        self.settings = settings
        self.sms = sms_sender

    async def _bump_limit(self, key: str, cap: int) -> None:
        count = await self.redis.incr(key)
        if count == 1:
            await self.redis.expire(key, 3600)
        if count > cap:
            raise RateLimited(key)

    async def request_code(self, phone: str, ip: str) -> None:
        """Генерирует и отправляет код. Бросает RateLimited / SmsError."""
        await self._bump_limit(f"smsreq:ip:{ip}", self.settings.sms_per_ip_hourly)
        await self._bump_limit(f"smsreq:phone:{phone}", self.settings.sms_per_phone_hourly)
        code = _generate_code(self.settings.sms_code_length)
        await self.redis.set(f"smscode:{phone}", code, ex=self.settings.sms_code_ttl)
        await self.sms.send_code(phone, code)

    async def verify_code(self, phone: str, code: str) -> bool:
        stored = await self.redis.get(f"smscode:{phone}")
        if stored is None:
            return False
        stored_str = stored.decode() if isinstance(stored, bytes) else str(stored)
        if not secrets.compare_digest(stored_str, code.strip()):
            return False
        await self.redis.delete(f"smscode:{phone}")
        return True

    async def create_session(self, web_user_id: int) -> str:
        """Создаёт сессию в Redis, возвращает подписанное значение для cookie."""
        token = secrets.token_urlsafe(32)
        ttl = self.settings.session_ttl_days * 86400
        await self.redis.set(f"sess:{token}", web_user_id, ex=ttl)
        return sign_value(token, self.settings.signing_secret)

    async def read_session(self, cookie_value: str | None) -> int | None:
        token = unsign_value(cookie_value, self.settings.signing_secret)
        if not token:
            return None
        value = await self.redis.get(f"sess:{token}")
        if value is None:
            return None
        return int(value)

    async def destroy_session(self, cookie_value: str | None) -> None:
        token = unsign_value(cookie_value, self.settings.signing_secret)
        if token:
            await self.redis.delete(f"sess:{token}")


def get_auth_service(request: Request) -> AuthService:
    return AuthService(
        request.app.state.redis,
        request.app.state.settings,
        request.app.state.sms_sender,
    )


async def get_current_web_user(
    request: Request,
    auth: Annotated[AuthService, Depends(get_auth_service)],
) -> WebUser | None:
    """Текущий пользователь сайта или None. Сессия БД берётся из app.state."""
    web_user_id = await auth.read_session(request.cookies.get(SESSION_COOKIE))
    if web_user_id is None:
        return None
    async with request.app.state.session_factory() as session:
        user = await WebUserRepository(session).get_by_id(web_user_id)
    if user is None or user.status == "banned":
        return None
    return user


# Зависимость-алиас текущего пользователя для обработчиков страниц
CurrentWebUser = Annotated[WebUser | None, Depends(get_current_web_user)]

# Удобный алиас: реальный IP клиента в обработчиках авторизации
client_ip = get_client_ip
