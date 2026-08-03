"""Тесты веб-API кабинета: авторизация по почте и защита эндпоинтов."""

import os
from zoneinfo import ZoneInfo

os.environ.setdefault("BOT_TOKEN", "42:TEST")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

from fastapi.testclient import TestClient  # noqa: E402

from services.email_service import ConsoleEmailSender  # noqa: E402
from tests.fakes import FakeRedis  # noqa: E402
from web.app import app  # noqa: E402
from web.app import settings as app_settings  # noqa: E402

EMAIL = "test@example.com"


def make_client() -> tuple[TestClient, FakeRedis]:
    redis = FakeRedis()
    app.state.settings = app_settings
    app.state.redis = redis
    app.state.tz = ZoneInfo("Europe/Moscow")
    app.state.email_sender = ConsoleEmailSender()
    return TestClient(app), redis


def test_protected_endpoints_require_auth():
    client, _ = make_client()
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/reading", json={"spread_id": "card_of_day"}).status_code == 401
    assert client.get("/api/history").status_code == 401
    assert client.post("/api/profile", json={"tone": "warm"}).status_code == 401
    assert client.post("/api/pay", json={"plan": "pack_5"}).status_code == 401


def test_request_code_validates_email():
    client, _ = make_client()
    assert client.post("/api/auth/request-code", json={"email": "nope"}).status_code == 400
    response = client.post("/api/auth/request-code", json={"email": EMAIL})
    assert response.status_code == 200


def test_verify_rejects_wrong_code():
    client, redis = make_client()
    client.post("/api/auth/request-code", json={"email": EMAIL})
    assert f"emailcode:{EMAIL}" in redis.data
    response = client.post("/api/auth/verify", json={"email": EMAIL, "code": "000000"})
    assert response.status_code == 400


def test_verify_normalizes_email_case():
    client, redis = make_client()
    client.post("/api/auth/request-code", json={"email": "Test@Example.COM"})
    # код сохранён по нормализованному адресу
    assert f"emailcode:{EMAIL}" in redis.data


def test_teaser_from_html_strips_tags_and_truncates():
    from web.api import _teaser_from_html

    # Короткий текст возвращается целиком, без изменений
    assert _teaser_from_html("<b>Привет</b> мир") == "Привет мир"

    # Длинный HTML: теги вырезаны, длина ограничена, режется по границе предложения
    long_html = "<blockquote>" + ("Карты говорят о переменах. " * 20) + "</blockquote>"
    teaser = _teaser_from_html(long_html, limit=100)
    assert "<" not in teaser
    assert len(teaser) <= 100
    assert teaser.endswith(".")  # обрезка по концу предложения
