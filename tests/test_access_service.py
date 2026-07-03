"""Тесты порядка списания и возврата раскладов в AccessService."""

# mypy: disable-error-code="arg-type"
# Фейки (FakeUser и др.) намеренно подставляются вместо моделей БД

from dataclasses import dataclass, field

from services.access_service import (
    SOURCE_BONUS,
    SOURCE_FREE,
    SOURCE_PAID,
    SOURCE_SUBSCRIPTION,
    AccessService,
)
from services.limit_service import LimitService
from tests.test_limits import FakeRedis


@dataclass
class FakeUser:
    id: int = 1
    tg_id: int = 100
    paid_readings: int = 0
    bonus_readings: int = 0


@dataclass
class FakeSubscription:
    expires_at: object = None


class FakeUserRepo:
    """Работает с балансами FakeUser так же, как UserRepository с моделью."""

    async def consume_paid_reading(self, user: FakeUser) -> bool:
        if user.paid_readings <= 0:
            return False
        user.paid_readings -= 1
        return True

    async def consume_bonus_reading(self, user: FakeUser) -> bool:
        if user.bonus_readings <= 0:
            return False
        user.bonus_readings -= 1
        return True

    async def add_paid_readings(self, user: FakeUser, count: int) -> None:
        user.paid_readings += count

    async def add_bonus_readings(self, user: FakeUser, count: int) -> None:
        user.bonus_readings += count


@dataclass
class FakeSubscriptionRepo:
    active: FakeSubscription | None = field(default=None)

    async def get_active(self, user_id: int) -> FakeSubscription | None:
        return self.active


def make_access(
    free_per_day: int = 1, subscription: FakeSubscription | None = None
) -> AccessService:
    limits = LimitService(FakeRedis(), free_per_day=free_per_day, timezone="Europe/Moscow")  # type: ignore[arg-type]
    return AccessService(limits, FakeUserRepo(), FakeSubscriptionRepo(active=subscription))  # type: ignore[arg-type]


async def test_subscription_gives_unlimited_access() -> None:
    access = make_access(free_per_day=0, subscription=FakeSubscription())
    user = FakeUser()
    for _ in range(10):
        assert await access.consume(user) == SOURCE_SUBSCRIPTION


async def test_consume_order_free_then_paid_then_bonus() -> None:
    access = make_access(free_per_day=1)
    user = FakeUser(paid_readings=1, bonus_readings=1)
    assert await access.consume(user) == SOURCE_FREE
    assert await access.consume(user) == SOURCE_PAID
    assert await access.consume(user) == SOURCE_BONUS
    assert await access.consume(user) is None


async def test_premium_requires_subscription() -> None:
    user = FakeUser(paid_readings=100)
    assert not await make_access().can_use_premium(user)
    assert await make_access(subscription=FakeSubscription()).can_use_premium(user)


async def test_refund_returns_to_same_source() -> None:
    access = make_access(free_per_day=1)
    user = FakeUser(paid_readings=1)

    source = await access.consume(user)  # free
    await access.refund(user, source)
    assert await access.limits.get_remaining(user.tg_id) == 1

    await access.limits.consume(user.tg_id)  # исчерпали бесплатный
    source = await access.consume(user)
    assert source == SOURCE_PAID
    await access.refund(user, source)
    assert user.paid_readings == 1


async def test_refund_none_is_noop() -> None:
    access = make_access(free_per_day=1)
    user = FakeUser()
    await access.refund(user, None)
    assert await access.limits.get_remaining(user.tg_id) == 1
    assert user.paid_readings == 0 and user.bonus_readings == 0


async def test_status_aggregates_everything() -> None:
    access = make_access(free_per_day=2, subscription=None)
    user = FakeUser(paid_readings=5, bonus_readings=3)
    status = await access.get_status(user)
    assert status.free_remaining == 2
    assert status.paid_readings == 5
    assert status.bonus_readings == 3
    assert not status.has_subscription
    assert status.can_read
