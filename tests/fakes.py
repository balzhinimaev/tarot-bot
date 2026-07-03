"""Общие тестовые заглушки для веба."""


class FakeRedis:
    """In-memory заглушка Redis: поддерживает get/set/incr/expire/delete."""

    def __init__(self) -> None:
        self.data: dict[str, object] = {}

    async def get(self, key: str) -> object | None:
        return self.data.get(key)

    async def set(self, key: str, value: object, ex: int | None = None) -> None:
        self.data[key] = value

    async def incr(self, key: str) -> int:
        self.data[key] = int(self.data.get(key, 0)) + 1  # type: ignore[call-overload]
        return self.data[key]  # type: ignore[return-value]

    async def decr(self, key: str) -> int:
        self.data[key] = int(self.data.get(key, 0)) - 1  # type: ignore[call-overload]
        return self.data[key]  # type: ignore[return-value]

    async def expire(self, key: str, seconds: int) -> None:
        pass

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)

    async def aclose(self) -> None:
        pass
