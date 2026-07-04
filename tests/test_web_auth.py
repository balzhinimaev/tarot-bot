"""Тесты авторизации сайта: нормализация email, коды, rate-limit, сессии."""

import os

os.environ.setdefault("BOT_TOKEN", "42:TEST")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

import pytest  # noqa: E402

from core.config import get_settings  # noqa: E402
from services.email_service import ConsoleEmailSender  # noqa: E402
from tests.fakes import FakeRedis  # noqa: E402
from web.auth import AuthService, RateLimited, normalize_email  # noqa: E402

settings = get_settings()


def test_normalize_email_variants():
    assert normalize_email("  User@Example.COM ") == "user@example.com"
    assert normalize_email("a.b+tag@mail.ru") == "a.b+tag@mail.ru"


def test_normalize_email_invalid():
    assert normalize_email("") is None
    assert normalize_email("nope") is None
    assert normalize_email("a@b") is None
    assert normalize_email("@example.com") is None
    assert normalize_email("a b@example.com") is None
    assert normalize_email("a@" + "x" * 260 + ".com") is None


def make_auth() -> tuple[AuthService, FakeRedis]:
    redis = FakeRedis()
    return AuthService(redis, settings, ConsoleEmailSender()), redis  # type: ignore[arg-type]


async def test_request_and_verify_code():
    auth, redis = make_auth()
    await auth.request_code("a@example.com", "1.1.1.1")
    code = redis.data["emailcode:a@example.com"]
    assert len(str(code)) == settings.email_code_length
    assert await auth.verify_code("a@example.com", str(code))
    # код одноразовый — после успешной проверки удалён
    assert "emailcode:a@example.com" not in redis.data


async def test_verify_wrong_code():
    auth, _ = make_auth()
    await auth.request_code("b@example.com", "1.1.1.1")
    assert not await auth.verify_code("b@example.com", "000000")
    assert not await auth.verify_code("other@example.com", "000000")


async def test_request_code_rate_limited_per_address():
    auth, _ = make_auth()
    with pytest.raises(RateLimited):
        for _ in range(settings.email_per_address_hourly + 1):
            await auth.request_code("c@example.com", "1.1.1.1")


async def test_request_code_rate_limited_per_ip():
    auth, _ = make_auth()
    with pytest.raises(RateLimited):
        for i in range(settings.email_per_ip_hourly + 1):
            await auth.request_code(f"user{i}@example.com", "2.2.2.2")


async def test_session_roundtrip_and_logout():
    auth, redis = make_auth()
    cookie = await auth.create_session(42)
    assert any(k.startswith("usess:") for k in redis.data)  # новый префикс единых сессий
    assert await auth.read_session(cookie) == 42
    await auth.destroy_session(cookie)
    assert await auth.read_session(cookie) is None


async def test_read_session_rejects_forged_cookie():
    auth, _ = make_auth()
    assert await auth.read_session("totally.fake") is None
    assert await auth.read_session(None) is None
