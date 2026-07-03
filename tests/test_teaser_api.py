"""Тесты эндпоинта тизерного гадания: лимит 1/устройство (cookie) и потолок на IP."""

import os
from zoneinfo import ZoneInfo

os.environ.setdefault("BOT_TOKEN", "42:TEST")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

from fastapi.testclient import TestClient  # noqa: E402

from services.teaser_service import TeaserResult  # noqa: E402
from tests.fakes import FakeRedis  # noqa: E402
from web.api import TEASER_COOKIE  # noqa: E402
from web.app import app  # noqa: E402
from web.app import settings as app_settings  # noqa: E402
from web.security import sign_value  # noqa: E402

BIRTH = {"day": 13, "month": 6, "year": 1990}


class FakeTeaserService:
    def __init__(self) -> None:
        self.calls = 0

    async def reading(self, birth):
        self.calls += 1
        return TeaserResult(
            card_name="Звезда", reversed=False, sign="Близнецы", life_path=2, text="Доброе утро."
        )


def make_client() -> tuple[TestClient, FakeRedis, FakeTeaserService]:
    redis = FakeRedis()
    teaser = FakeTeaserService()
    app.state.settings = app_settings
    app.state.redis = redis
    app.state.tz = ZoneInfo("Europe/Moscow")
    app.state.teaser_service = teaser
    return TestClient(app), redis, teaser


def test_teaser_returns_reading_and_sets_cookie():
    client, redis, teaser = make_client()
    response = client.post("/api/teaser", json=BIRTH)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["card"] == "Звезда"
    assert teaser.calls == 1
    assert TEASER_COOKIE in response.cookies
    # IP-счётчик увеличился
    assert any(k.startswith("teaser:ip:") for k in redis.data)


def test_teaser_blocks_used_device():
    client, _, teaser = make_client()
    cookie = sign_value("1", app_settings.signing_secret)
    response = client.post("/api/teaser", json=BIRTH, cookies={TEASER_COOKIE: cookie})
    assert response.status_code == 200
    assert response.json()["status"] == "used"
    assert teaser.calls == 0  # генерацию не запускали


def test_teaser_blocks_when_ip_cap_reached():
    client, redis, teaser = make_client()
    # Предзаполняем счётчик IP до потолка
    today = __import__("datetime").datetime.now(app.state.tz).strftime("%Y-%m-%d")
    redis.data[f"teaser:ip:testclient:{today}"] = app_settings.teaser_ip_daily_cap
    response = client.post("/api/teaser", json=BIRTH)
    assert response.status_code == 429
    assert response.json()["status"] == "ip_limit"
    assert teaser.calls == 0


def test_teaser_rejects_bad_date():
    client, _, _ = make_client()
    response = client.post("/api/teaser", json={"day": 31, "month": 2, "year": 1990})
    assert response.status_code == 400
