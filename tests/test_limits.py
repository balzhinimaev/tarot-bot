"""Тесты дневного лимита бесплатных раскладов."""

from datetime import datetime

from services.limit_service import LimitService, seconds_until_midnight


class FakeRedis:
    """Минимальная заглушка Redis для тестов лимитов."""

    def __init__(self) -> None:
        self.data: dict[str, int] = {}

    async def get(self, key: str) -> int | None:
        return self.data.get(key)

    async def incr(self, key: str) -> int:
        self.data[key] = self.data.get(key, 0) + 1
        return self.data[key]

    async def decr(self, key: str) -> int:
        self.data[key] = self.data.get(key, 0) - 1
        return self.data[key]

    async def expire(self, key: str, seconds: int) -> None:
        pass


def make_service(free_per_day: int = 3) -> LimitService:
    fake_redis = FakeRedis()  # утиная типизация вместо настоящего Redis
    return LimitService(fake_redis, free_per_day=free_per_day, timezone="Europe/Moscow")  # type: ignore[arg-type]


async def test_fresh_user_has_full_limit() -> None:
    service = make_service()
    assert await service.get_remaining(1) == 3
    assert await service.check_available(1)


async def test_consume_decreases_remaining() -> None:
    service = make_service()
    await service.consume(1)
    assert await service.get_remaining(1) == 2


async def test_limit_exhausted() -> None:
    service = make_service(free_per_day=2)
    await service.consume(1)
    await service.consume(1)
    assert await service.get_remaining(1) == 0
    assert not await service.check_available(1)


async def test_refund_returns_reading() -> None:
    service = make_service()
    await service.consume(1)
    await service.refund(1)
    assert await service.get_remaining(1) == 3


async def test_limits_are_per_user() -> None:
    service = make_service()
    await service.consume(1)
    assert await service.get_remaining(2) == 3


def test_seconds_until_midnight() -> None:
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("Europe/Moscow")
    now = datetime(2026, 6, 12, 23, 59, 0, tzinfo=tz)
    assert seconds_until_midnight(now) == 60
    noon = datetime(2026, 6, 12, 12, 0, 0, tzinfo=tz)
    assert seconds_until_midnight(noon) == 12 * 3600
