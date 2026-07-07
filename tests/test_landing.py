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
    # CTA ведёт в Telegram через /go с сохранением UTM
    assert "/go?utm_source=vk&amp;utm_campaign=spring" in response.text
    assert len(fake.added) == 1
    event = fake.added[0]
    assert (event.event, event.payload) == ("visit", "lp-vk-spring")
    assert event.utm_source == "vk"


def test_landing_funnels_to_web_app():
    """Лендинг продаёт веб-версию: CTA — /go (трекер → /register), Telegram не рекламируем."""
    client, _ = make_client()
    text = client.get("/", headers=HUMAN_UA).text
    assert "Telegram" not in text  # трафик ведём только на веб
    assert 'href="/go"' in text
    assert 'href="/register"' in text  # «Войти» в шапке
    # Прайс виден на витрине (требование прозрачности для ЮKassa)
    assert "₽" in text
    assert "ЮKassa" in text
    # Требование Директа для темы гаданий: никаких гарантий результата
    assert "гарант" not in text.lower() or "не гарантией" in text.lower()
    assert "18+" in text


def test_landing_renders_card_meanings_from_lore():
    """Секция «Что означают карты» рендерится из card_lore.json (8 карт)."""
    client, _ = make_client()
    text = client.get("/", headers=HUMAN_UA).text
    assert "Что означают карты" in text
    for name in ("Шут", "Влюблённые", "Башня", "Луна"):
        assert name in text
    assert "/static/cards/thumbs/major_00.jpg" in text


def test_landing_has_no_metrika_without_id(monkeypatch):
    monkeypatch.setattr(app_settings, "yandex_metrika_id", "")
    client, _ = make_client()
    text = client.get("/", headers=HUMAN_UA).text
    assert "mc.yandex.ru" not in text


def test_landing_has_metrika_with_id(monkeypatch):
    monkeypatch.setattr(app_settings, "yandex_metrika_id", "12345678")
    client, _ = make_client()
    text = client.get("/", headers=HUMAN_UA).text
    assert "mc.yandex.ru/metrika/tag.js" in text
    assert "12345678" in text


def test_card_static_whitelist():
    client, _ = make_client()
    ok = client.get("/static/cards/major_00.jpg")
    assert ok.status_code == 200
    assert ok.headers["cache-control"] == "public, max-age=86400"
    assert client.get("/static/cards/queen_of_nowhere.png").status_code == 404
    assert client.get("/static/cards/..%2F..%2F.env").status_code == 404
    assert client.get("/static/cards/nope_99.jpg").status_code == 404


def test_landing_skips_bot_visits():
    client, fake = make_client()
    response = client.get("/", headers={"user-agent": "TelegramBot (like TwitterBot)"})
    assert response.status_code == 200
    assert fake.added == []


def test_go_records_click_and_redirects_to_register():
    """CTA-клик пишется в воронку и уводит на веб-регистрацию с сохранением UTM."""
    client, fake = make_client()
    response = client.get("/go?utm_source=vk", headers=HUMAN_UA)
    assert response.status_code == 302
    assert response.headers["location"] == "/register?utm_source=vk"
    assert len(fake.added) == 1
    assert (fake.added[0].event, fake.added[0].payload) == ("click", "lp-vk")


def test_go_without_utm_redirects_to_register():
    client, fake = make_client()
    response = client.get("/go", headers=HUMAN_UA)
    assert response.status_code == 302
    assert response.headers["location"] == "/register"
    assert len(fake.added) == 1


def test_policy_page():
    client, _ = make_client()
    response = client.get("/policy")
    assert response.status_code == 200
    assert "развлекательных целях" in response.text


# ---------- SEO: справочник карт, sitemap, robots ----------


def test_cards_index_lists_all_cards():
    client, _ = make_client()
    r = client.get("/cards")
    assert r.status_code == 200
    assert "Значения карт Таро" in r.text
    assert r.text.count('href="/cards/') >= 78
    for suit in ("Старшие арканы", "Кубки", "Жезлы", "Мечи", "Пентакли"):
        assert suit in r.text
    assert 'rel="canonical"' in r.text


def test_card_page_renders_lore():
    client, _ = make_client()
    r = client.get("/cards/major_18")
    assert r.status_code == 200
    assert "Луна" in r.text
    assert "Прямое положение" in r.text
    assert "Перевёрнутое положение" in r.text
    for section in ("Любовь и отношения", "Работа и карьера", "Совет карты"):
        assert section in r.text
    assert 'href="/go"' in r.text  # CTA в воронку
    assert 'rel="canonical"' in r.text
    assert "BreadcrumbList" in r.text


def test_card_page_404_for_unknown():
    client, _ = make_client()
    assert client.get("/cards/queen_of_nowhere").status_code == 404


def test_sitemap_and_robots():
    client, _ = make_client()
    sm = client.get("/sitemap.xml")
    assert sm.status_code == 200
    assert sm.text.count("<loc>") >= 80
    assert "/cards/major_00" in sm.text
    rb = client.get("/robots.txt")
    assert rb.status_code == 200
    assert "Disallow: /app" in rb.text
    assert "Sitemap:" in rb.text
