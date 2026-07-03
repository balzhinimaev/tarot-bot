"""Репозиторий пользователей сайта (регистрация по телефону)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import WebUser


class WebUserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, web_user_id: int) -> WebUser | None:
        return await self.session.get(WebUser, web_user_id)

    async def get_by_phone(self, phone: str) -> WebUser | None:
        result = await self.session.execute(select(WebUser).where(WebUser.phone == phone))
        return result.scalar_one_or_none()

    async def get_or_create_by_phone(
        self, phone: str, source: str | None = None
    ) -> tuple[WebUser, bool]:
        """Возвращает (web_user, created). Источник пишется при первой регистрации."""
        user = await self.get_by_phone(phone)
        if user is not None:
            return user, False
        user = WebUser(phone=phone, source=source)
        self.session.add(user)
        await self.session.commit()
        return user, True

    async def add_paid_readings(self, user: WebUser, count: int) -> None:
        user.paid_readings += count
        await self.session.commit()

    async def consume_paid_reading(self, user: WebUser) -> bool:
        if user.paid_readings <= 0:
            return False
        user.paid_readings -= 1
        await self.session.commit()
        return True

    async def extend_subscription(self, user: WebUser, days: int) -> None:
        """Продлевает подписку на days дней от max(now, текущего окончания)."""
        now = datetime.now(UTC)
        base = (
            user.subscription_until
            if user.subscription_until and user.subscription_until > now
            else now
        )
        user.subscription_until = base + timedelta(days=days)
        await self.session.commit()

    @staticmethod
    def has_active_subscription(user: WebUser) -> bool:
        return user.subscription_until is not None and user.subscription_until > datetime.now(UTC)
