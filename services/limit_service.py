"""Дневной лимит бесплатных раскладов. Счётчик в Redis с TTL до полуночи."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from redis.asyncio import Redis


def seconds_until_midnight(now: datetime) -> int:
    """Сколько секунд осталось до полуночи (для TTL счётчика)."""
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(int((tomorrow - now).total_seconds()), 1)


class LimitService:
    def __init__(
        self, redis: Redis, free_per_day: int, timezone: str, key_prefix: str = "ulimit"
    ) -> None:
        self.redis = redis
        self.free_per_day = free_per_day
        self.tz = ZoneInfo(timezone)
        self.key_prefix = key_prefix

    def _key(self, user_id: int) -> str:
        today = datetime.now(self.tz).strftime("%Y-%m-%d")
        return f"{self.key_prefix}:{user_id}:{today}"

    async def get_used(self, user_id: int) -> int:
        value = await self.redis.get(self._key(user_id))
        return int(value) if value else 0

    async def get_remaining(self, user_id: int) -> int:
        return max(self.free_per_day - await self.get_used(user_id), 0)

    async def check_available(self, user_id: int) -> bool:
        return await self.get_remaining(user_id) > 0

    async def consume(self, user_id: int) -> None:
        """Списывает один расклад. TTL ключа — до конца дня."""
        key = self._key(user_id)
        count = await self.redis.incr(key)
        if count == 1:
            await self.redis.expire(key, seconds_until_midnight(datetime.now(self.tz)))

    async def refund(self, user_id: int) -> None:
        """Возвращает расклад (если генерация упала после списания)."""
        key = self._key(user_id)
        if await self.redis.get(key):
            await self.redis.decr(key)
