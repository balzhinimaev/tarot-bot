"""Доступ к раскладам: подписка → дневной бесплатный лимит → пакеты → бонусы.

Подписка даёт безлимит и премиум-расклады, ничего не списывается.
Остальные источники списываются по одному раскладу в порядке выше.
"""

from dataclasses import dataclass

from db.models import Subscription, User
from db.repositories import SubscriptionRepository, UserRepository
from services.limit_service import LimitService

# Источники списания — возвращаются из consume() и нужны для корректного refund()
SOURCE_SUBSCRIPTION = "subscription"
SOURCE_FREE = "free"
SOURCE_PAID = "paid"
SOURCE_BONUS = "bonus"


@dataclass(frozen=True)
class AccessStatus:
    subscription: Subscription | None
    free_remaining: int
    paid_readings: int
    bonus_readings: int

    @property
    def has_subscription(self) -> bool:
        return self.subscription is not None

    @property
    def can_read(self) -> bool:
        return (
            self.has_subscription
            or self.free_remaining > 0
            or self.paid_readings > 0
            or self.bonus_readings > 0
        )


class AccessService:
    def __init__(
        self,
        limits: LimitService,
        user_repo: UserRepository,
        subscription_repo: SubscriptionRepository,
    ) -> None:
        self.limits = limits
        self.user_repo = user_repo
        self.subscription_repo = subscription_repo

    async def get_status(self, user: User) -> AccessStatus:
        return AccessStatus(
            subscription=await self.subscription_repo.get_active(user.id),
            free_remaining=await self.limits.get_remaining(user.tg_id),
            paid_readings=user.paid_readings,
            bonus_readings=user.bonus_readings,
        )

    async def can_use_premium(self, user: User) -> bool:
        """Премиум-расклады доступны только с активной подпиской."""
        return await self.subscription_repo.get_active(user.id) is not None

    async def consume(self, user: User) -> str | None:
        """Списывает один расклад. Возвращает источник списания или None, если нечего списать."""
        if await self.subscription_repo.get_active(user.id) is not None:
            return SOURCE_SUBSCRIPTION
        if await self.limits.check_available(user.tg_id):
            await self.limits.consume(user.tg_id)
            return SOURCE_FREE
        if await self.user_repo.consume_paid_reading(user):
            return SOURCE_PAID
        if await self.user_repo.consume_bonus_reading(user):
            return SOURCE_BONUS
        return None

    async def refund(self, user: User, source: str | None) -> None:
        """Возвращает списанный расклад тому же источнику (после сбоя генерации)."""
        if source == SOURCE_FREE:
            await self.limits.refund(user.tg_id)
        elif source == SOURCE_PAID:
            await self.user_repo.add_paid_readings(user, 1)
        elif source == SOURCE_BONUS:
            await self.user_repo.add_bonus_readings(user, 1)
        # SOURCE_SUBSCRIPTION и None — возвращать нечего
