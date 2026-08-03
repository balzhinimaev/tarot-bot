"""Авторизация на сайте: почта + код (passwordless), серверные сессии в Redis.

Код подтверждения и счётчики анти-абьюза живут в Redis с TTL. Сессия — случайный
токен в Redis, в cookie кладётся его HMAC-подписанная форма (web/security.py), так
что украсть/подделать сессию без секрета нельзя. В сессии хранится id единого
пользователя (users.id) — веб и бот работают с одной таблицей.
"""

import re
import secrets
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, Request
from redis.asyncio import Redis

from core.config import Settings
from core.logging import get_logger
from db.models import User
from db.repositories import UserRepository
from services.email_service import EmailSender
from web.security import get_client_ip, sign_value, unsign_value

logger = get_logger(__name__)

SESSION_COOKIE = "arcana_session"
# Простая, но практичная проверка адреса (EmailStr тянет лишнюю зависимость)
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


class RateLimited(Exception):
    """Слишком много запросов кода с адреса или IP."""


def normalize_email(raw: str) -> str | None:
    """Нормализует email (trim + lower). None — адрес не распознан."""
    email = (raw or "").strip().lower()
    if not email or len(email) > 255 or not _EMAIL_RE.match(email):
        return None
    return email


def _generate_code(length: int) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


class AuthService:
    def __init__(self, redis: Redis, settings: Settings, email_sender: EmailSender) -> None:
        self.redis = redis
        self.settings = settings
        self.email_sender = email_sender

    async def _bump_limit(self, key: str, cap: int) -> None:
        count = await self.redis.incr(key)
        if count == 1:
            await self.redis.expire(key, 3600)
        if count > cap:
            raise RateLimited(key)

    async def _incr_stat(self, name: str) -> None:
        """Вечные счётчики воронки входа (total + по дням) — durable в Redis.

        Позволяют сравнить «отправлено кодов» (code_requested) с «входов»
        (login_success) и видеть недоходы. Читать: redis GET stat:<name>:total.
        """
        day = datetime.now(ZoneInfo(self.settings.timezone)).strftime("%Y-%m-%d")
        await self.redis.incr(f"stat:{name}:total")
        dkey = f"stat:{name}:{day}"
        if await self.redis.incr(dkey) == 1:
            await self.redis.expire(dkey, 120 * 86400)

    def _is_demo(self, email: str) -> bool:
        s = self.settings
        if not (s.demo_login_email and s.demo_login_code):
            return False
        return email == s.demo_login_email.lower()

    async def request_code(self, email: str, ip: str) -> None:
        """Генерирует и отправляет код. Бросает RateLimited / EmailError."""
        if self._is_demo(email):
            return  # демо-аккаунт: письмо не шлём, код фиксированный
        await self._bump_limit(f"emailreq:ip:{ip}", self.settings.email_per_ip_hourly)
        await self._bump_limit(f"emailreq:email:{email}", self.settings.email_per_address_hourly)
        code = _generate_code(self.settings.email_code_length)
        await self.redis.set(f"emailcode:{email}", code, ex=self.settings.email_code_ttl)
        await self.email_sender.send_code(email, code)
        await self._incr_stat("code_requested")

    async def verify_code(self, email: str, code: str) -> bool:
        if self._is_demo(email):
            return secrets.compare_digest(self.settings.demo_login_code, code.strip())
        stored = await self.redis.get(f"emailcode:{email}")
        if stored is None:
            return False
        stored_str = stored.decode() if isinstance(stored, bytes) else str(stored)
        if not secrets.compare_digest(stored_str, code.strip()):
            return False
        await self.redis.delete(f"emailcode:{email}")
        return True

    async def create_session(self, user_id: int) -> str:
        """Создаёт сессию в Redis, возвращает подписанное значение для cookie."""
        token = secrets.token_urlsafe(32)
        ttl = self.settings.session_ttl_days * 86400
        await self.redis.set(f"usess:{token}", user_id, ex=ttl)
        await self._incr_stat("login_success")
        return sign_value(token, self.settings.signing_secret)

    async def read_session(self, cookie_value: str | None) -> int | None:
        token = unsign_value(cookie_value, self.settings.signing_secret)
        if not token:
            return None
        value = await self.redis.get(f"usess:{token}")
        if value is None:
            return None
        return int(value)

    async def destroy_session(self, cookie_value: str | None) -> None:
        token = unsign_value(cookie_value, self.settings.signing_secret)
        if token:
            await self.redis.delete(f"usess:{token}")


def get_auth_service(request: Request) -> AuthService:
    return AuthService(
        request.app.state.redis,
        request.app.state.settings,
        request.app.state.email_sender,
    )


async def get_current_web_user(
    request: Request,
    auth: Annotated[AuthService, Depends(get_auth_service)],
) -> User | None:
    """Текущий пользователь сайта (единая таблица users) или None."""
    user_id = await auth.read_session(request.cookies.get(SESSION_COOKIE))
    if user_id is None:
        return None
    async with request.app.state.session_factory() as session:
        user = await UserRepository(session).get_by_id(user_id)
    if user is None or user.status == "banned":
        return None
    return user


# Зависимость-алиас текущего пользователя для обработчиков страниц
CurrentWebUser = Annotated[User | None, Depends(get_current_web_user)]

# Удобный алиас: реальный IP клиента в обработчиках авторизации
client_ip = get_client_ip
