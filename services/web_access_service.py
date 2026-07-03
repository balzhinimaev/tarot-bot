"""Доступ к раскладам для пользователей сайта.

Порядок: подписка-безлимит → дневной бесплатный лимит → купленные пакеты.
Зеркалит логику services/access_service.py, но для WebUser (без Telegram и
без таблицы subscriptions — подписка хранится полем subscription_until).
"""

from dataclasses import dataclass

from db.models import WebUser
from db.repositories import WebUserRepository
from services.limit_service import LimitService

SOURCE_SUBSCRIPTION = "subscription"
SOURCE_FREE = "free"
SOURCE_PAID = "paid"


@dataclass(frozen=True)
class WebAccessStatus:
    has_subscription: bool
    free_remaining: int
    paid_readings: int

    @property
    def can_read(self) -> bool:
        return self.has_subscription or self.free_remaining > 0 or self.paid_readings > 0


class WebAccessService:
    def __init__(self, limits: LimitService, web_users: WebUserRepository) -> None:
        self.limits = limits
        self.web_users = web_users

    async def get_status(self, user: WebUser) -> WebAccessStatus:
        return WebAccessStatus(
            has_subscription=WebUserRepository.has_active_subscription(user),
            free_remaining=await self.limits.get_remaining(user.id),
            paid_readings=user.paid_readings,
        )

    async def consume(self, user: WebUser) -> str | None:
        """Списывает один расклад, возвращает источник списания или None."""
        if WebUserRepository.has_active_subscription(user):
            return SOURCE_SUBSCRIPTION
        if await self.limits.check_available(user.id):
            await self.limits.consume(user.id)
            return SOURCE_FREE
        if await self.web_users.consume_paid_reading(user):
            return SOURCE_PAID
        return None

    async def refund(self, user: WebUser, source: str | None) -> None:
        """Возвращает списанный расклад тому же источнику после сбоя генерации."""
        if source == SOURCE_FREE:
            await self.limits.refund(user.id)
        elif source == SOURCE_PAID:
            await self.web_users.add_paid_readings(user, 1)
