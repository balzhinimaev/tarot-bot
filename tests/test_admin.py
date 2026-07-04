"""Тесты админки: фильтр доступа, парсинг поиска, unit-экономика, рассылка."""

from types import SimpleNamespace

from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter

from admin.broadcast_service import BroadcastService
from admin.filters import IsAdmin, parse_user_query
from admin.stats_service import build_economics

# --- parse_user_query ---------------------------------------------------------


def test_parse_tg_id():
    assert parse_user_query("123456") == (123456, None, None)
    assert parse_user_query("  123456  ") == (123456, None, None)


def test_parse_username():
    assert parse_user_query("@alex") == (None, "alex", None)
    assert parse_user_query("alex") == (None, "alex", None)


def test_parse_email():
    assert parse_user_query("User@Example.com") == (None, None, "user@example.com")
    assert parse_user_query("a.b+t@mail.ru") == (None, None, "a.b+t@mail.ru")
    # @name без точки после @ — это username, не email
    assert parse_user_query("@name") == (None, "name", None)


def test_parse_empty():
    assert parse_user_query("   ") == (None, None, None)
    assert parse_user_query("@") == (None, "", None)


# --- IsAdmin -------------------------------------------------------------------


async def test_is_admin_allows_listed_id():
    settings = SimpleNamespace(admin_ids=[42])
    event = SimpleNamespace(from_user=SimpleNamespace(id=42))
    assert await IsAdmin()(event, settings) is True  # type: ignore[arg-type]


async def test_is_admin_rejects_other_id():
    settings = SimpleNamespace(admin_ids=[42])
    event = SimpleNamespace(from_user=SimpleNamespace(id=7))
    assert await IsAdmin()(event, settings) is False  # type: ignore[arg-type]


async def test_is_admin_rejects_no_user():
    settings = SimpleNamespace(admin_ids=[42])
    event = SimpleNamespace(from_user=None)
    assert await IsAdmin()(event, settings) is False  # type: ignore[arg-type]


# --- build_economics -------------------------------------------------------------


def test_economics_basic():
    eco = build_economics(
        revenue_stars=1000,
        cost_usd=3.0,
        paying_users=4,
        total_users=100,
        readings_count=300,
        stars_to_usd=0.013,
    )
    assert eco.revenue_usd == 13.0
    assert eco.margin_usd == 10.0
    assert eco.margin_percent is not None and round(eco.margin_percent, 1) == 76.9
    assert eco.arppu_usd == 3.25
    assert eco.conversion_percent == 4.0
    assert eco.cost_per_reading_usd == 0.01


def test_economics_handles_zero_division():
    eco = build_economics(
        revenue_stars=0,
        cost_usd=0.0,
        paying_users=0,
        total_users=0,
        readings_count=0,
        stars_to_usd=0.013,
    )
    assert eco.revenue_usd == 0.0
    assert eco.margin_percent is None
    assert eco.arppu_usd is None
    assert eco.conversion_percent is None
    assert eco.cost_per_reading_usd is None


# --- BroadcastService -------------------------------------------------------------


class FakeBot:
    """Бот, который для заданных chat_id кидает нужные исключения copy_message."""

    def __init__(self, forbidden: set[int] | None = None, broken: set[int] | None = None):
        self.forbidden = forbidden or set()
        self.broken = broken or set()
        self.sent: list[int] = []
        self.retry_once: set[int] = set()

    async def copy_message(self, chat_id: int, from_chat_id: int, message_id: int) -> None:
        if chat_id in self.retry_once:
            self.retry_once.discard(chat_id)
            raise TelegramRetryAfter(
                method=SimpleNamespace(),  # type: ignore[arg-type]
                message="flood",
                retry_after=0,
            )
        if chat_id in self.forbidden:
            raise TelegramForbiddenError(
                method=SimpleNamespace(),  # type: ignore[arg-type]
                message="blocked",
            )
        if chat_id in self.broken:
            raise RuntimeError("user deactivated")
        self.sent.append(chat_id)


async def test_broadcast_counts_results():
    bot = FakeBot(forbidden={2}, broken={3})
    report = await BroadcastService(per_second=100_000).run(
        bot,  # type: ignore[arg-type]
        [1, 2, 3, 4],
        from_chat_id=0,
        message_id=0,
    )
    assert report.sent == 2
    assert report.blocked == 1
    assert report.failed == 1
    assert report.total == 4
    assert bot.sent == [1, 4]


async def test_broadcast_retries_after_flood_limit():
    bot = FakeBot()
    bot.retry_once = {5}
    report = await BroadcastService(per_second=100_000).run(
        bot,  # type: ignore[arg-type]
        [5],
        from_chat_id=0,
        message_id=0,
    )
    assert report.sent == 1
    assert bot.sent == [5]
