"""Тесты лендинга (Фаза 4): payload из UTM, фильтр ботов, маршруты и аналитика."""

import os

# Подстраховка для запуска без .env: Settings читает обязательные поля из окружения
os.environ.setdefault("BOT_TOKEN", "42:TEST")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

from fastapi.testclient import TestClient  # noqa: E402

from bot.utils import parse_start_payload  # noqa: E402
from web.app import app, get_session  # noqa: E402
from web.app import settings as app_settings  # noqa: E402
from web.landing import UtmTags, build_start_payload, is_bot_user_agent  # noqa: E402

# --- build_start_payload ---------------------------------------------------------


def test_payload_without_utm():
    assert build_start_payload(UtmTags()) == "lp"


def test_payload_with_utm():
    utm = UtmTags(source="vk", medium="cpc", campaign="spring2026")
    assert build_start_payload(utm) == "lp-vk-cpc-spring2026"


def test_payload_sanitizes_forbidden_chars():
    utm = UtmTags(source="вк ads!", medium="cpc", campaign="весна")
    # Кириллица и спецсимволы выбрасываются, пустые части пропускаются
    assert build_start_payload(utm) == "lp-ads-cpc"


def test_payload_fits_telegram_limit():
    utm = UtmTags(source="a" * 100, medium="b" * 100, campaign="c" * 100)
    payload = build_start_payload(utm)
    assert len(payload) <= 64


def test_payload_accepted_by_bot_parser():
    # Лендинг и бот должны говорить на одном языке: payload проходит SOURCE_RE
    utm = UtmTags(source="google", medium="cpc", campaign="test_01")
    payload = build_start_payload(utm)
    assert parse_start_payload(payload) == payload


# --- is_bot_user_agent -----------------------------------------------------------


def test_bot_user_agents_detected():
    assert is_bot_user_agent("TelegramBot (like TwitterBot)")
    assert is_bot_user_agent("Mozilla/5.0 (compatible; Googlebot/2.1)")
    assert is_bot_user_agent("facebookexternalhit/1.1")
    assert is_bot_user_agent("curl/8.5.0")


def test_human_user_agent_passes():
    assert not is_bot_user_agent("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Safari/604.1")
    assert not is_bot_user_agent(None)


# --- Маршруты --------------------------------------------------------------------


class FakeSession:
    """Записывает add/commit вместо реальной БД."""

    def __init__(self) -> None:
        self.added: list = []
        self.commits = 0

    def add(self, obj) -> None:
        self.added.append(obj)

    async def commit(self) -> None:
        self.commits += 1


def make_client() -> tuple[TestClient, FakeSession]:
    fake = FakeSession()
    app.dependency_overrides[get_session] = lambda: fake
    # Без контекстного менеджера lifespan не выполняется — БД и вебхук не трогаем
    return TestClient(app, follow_redirects=False), fake


def teardown_function() -> None:
    app.dependency_overrides.clear()


HUMAN_UA = {"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Safari/604.1"}


def test_landing_renders_and_records_visit():
    client, fake = make_client()
    response = client.get("/?utm_source=vk&utm_campaign=spring", headers=HUMAN_UA)
    assert response.status_code == 200
    assert "Arcana" in response.text
    # CTA ведёт на регистрацию с сохранением UTM, не в Telegram
    assert "/register?utm_source=vk&amp;utm_campaign=spring" in response.text
    assert len(fake.added) == 1
    event = fake.added[0]
    assert (event.event, event.payload) == ("visit", "lp-vk-spring")
    assert event.utm_source == "vk"


def test_landing_has_no_telegram_or_stars():
    client, _ = make_client()
    text = client.get("/", headers=HUMAN_UA).text.lower()
    for forbidden in ("telegram", "t.me", "stars", "звёзд", "звезд", "⭐"):
        assert forbidden not in text, f"лендинг не должен упоминать {forbidden!r}"


def test_landing_skips_bot_visits():
    client, fake = make_client()
    response = client.get("/", headers={"user-agent": "TelegramBot (like TwitterBot)"})
    assert response.status_code == 200
    assert fake.added == []


def test_go_records_click_and_redirects(monkeypatch):
    monkeypatch.setattr(app_settings, "bot_username", "testbot")
    client, fake = make_client()
    response = client.get("/go?utm_source=vk", headers=HUMAN_UA)
    assert response.status_code == 302
    assert response.headers["location"] == "https://t.me/testbot?start=lp-vk"
    assert len(fake.added) == 1
    assert (fake.added[0].event, fake.added[0].payload) == ("click", "lp-vk")


def test_go_without_username_is_503(monkeypatch):
    monkeypatch.setattr(app_settings, "bot_username", "")
    client, _ = make_client()
    assert client.get("/go", headers=HUMAN_UA).status_code == 503


def test_policy_page():
    client, _ = make_client()
    response = client.get("/policy")
    assert response.status_code == 200
    assert "развлекательных целях" in response.text
