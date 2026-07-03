"""Тесты авторизации сайта: нормализация телефона, коды, rate-limit, сессии."""

import os

os.environ.setdefault("BOT_TOKEN", "42:TEST")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

import pytest  # noqa: E402

from core.config import get_settings  # noqa: E402
from services.sms_service import ConsoleSmsSender  # noqa: E402
from tests.fakes import FakeRedis  # noqa: E402
from web.auth import AuthService, RateLimited, normalize_phone  # noqa: E402

settings = get_settings()


def test_normalize_phone_variants():
    assert normalize_phone("+7 999 123-45-67") == "79991234567"
    assert normalize_phone("89991234567") == "79991234567"
    assert normalize_phone("9991234567") == "79991234567"
    assert normalize_phone("7 (999) 123 45 67") == "79991234567"


def test_normalize_phone_invalid():
    assert normalize_phone("123") is None
    assert normalize_phone("") is None
    assert normalize_phone("abcdefghij") is None


def make_auth() -> tuple[AuthService, FakeRedis]:
    redis = FakeRedis()
    return AuthService(redis, settings, ConsoleSmsSender()), redis  # type: ignore[arg-type]


async def test_request_and_verify_code():
    auth, redis = make_auth()
    await auth.request_code("79990000001", "1.1.1.1")
    code = redis.data["smscode:79990000001"]
    assert await auth.verify_code("79990000001", str(code))
    # код одноразовый — после успешной проверки удалён
    assert "smscode:79990000001" not in redis.data


async def test_verify_wrong_code():
    auth, redis = make_auth()
    await auth.request_code("79990000002", "1.1.1.1")
    assert not await auth.verify_code("79990000002", "00000")


async def test_request_code_rate_limited_per_phone():
    auth, _ = make_auth()
    with pytest.raises(RateLimited):
        for _ in range(settings.sms_per_phone_hourly + 1):
            await auth.request_code("79990000003", "1.1.1.1")


async def test_session_roundtrip_and_logout():
    auth, _ = make_auth()
    cookie = await auth.create_session(42)
    assert await auth.read_session(cookie) == 42
    await auth.destroy_session(cookie)
    assert await auth.read_session(cookie) is None


async def test_read_session_rejects_forged_cookie():
    auth, _ = make_auth()
    assert await auth.read_session("totally.fake") is None
    assert await auth.read_session(None) is None
