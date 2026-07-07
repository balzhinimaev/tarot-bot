"""Матрица судьбы: арифметика позиций, лор арканов, доступ к API."""

import os
from datetime import date

os.environ.setdefault("BOT_TOKEN", "42:TEST")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

from zoneinfo import ZoneInfo  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from services.email_service import ConsoleEmailSender  # noqa: E402
from services.matrix_service import (  # noqa: E402
    ARCANA,
    calc_matrix,
    calc_pair_arcana,
    reduce22,
)
from tests.fakes import FakeRedis  # noqa: E402
from web.app import app  # noqa: E402
from web.app import settings as app_settings  # noqa: E402


def test_reduce22():
    assert reduce22(5) == 5
    assert reduce22(22) == 22
    assert reduce22(23) == 5  # 2+3
    assert reduce22(29) == 11
    assert reduce22(1990) == 19  # 1+9+9+0


def test_arcana_catalog_covers_all_22():
    assert set(ARCANA.keys()) == set(range(1, 23))
    for info in ARCANA.values():
        assert info["name"]
        assert info["archetype"]
        assert info["general"]
        assert info["card_id"].startswith("major_")
    # 22-й аркан в матрице — Шут
    assert ARCANA[22]["card_id"] == "major_00"


def test_calc_matrix_known_date():
    positions = {p.key: p for p in calc_matrix(date(1990, 5, 15))}
    assert positions["a"].num == 15
    assert positions["b"].num == 5
    assert positions["c"].num == 19  # 1+9+9+0
    assert positions["d"].num == 12  # 15+5+19=39 → 3+9
    assert positions["e"].num == 6  # 15+5+19+12=51 → 5+1
    assert len(positions) == 12
    for p in positions.values():
        assert 1 <= p.num <= 22


def test_calc_pair_in_range():
    nums = calc_pair_arcana(date(1990, 5, 15), date(1992, 11, 3))
    assert set(nums) == {"partner1", "partner2", "pair"}
    for n in nums.values():
        assert 1 <= n <= 22


def test_matrix_api_requires_auth():
    app.state.settings = app_settings
    app.state.redis = FakeRedis()
    app.state.tz = ZoneInfo("Europe/Moscow")
    app.state.email_sender = ConsoleEmailSender()
    client = TestClient(app)
    assert client.post("/api/matrix", json={"birth_date": "15.05.1990"}).status_code == 401
    body = {"birth_date_1": "15.05.1990", "birth_date_2": "03.11.1992"}
    assert client.post("/api/compatibility", json=body).status_code == 401


def test_year_arcana_in_range():
    from services.matrix_service import year_arcana

    for y in (2025, 2026, 2027):
        n = year_arcana(date(1990, 5, 15), y)
        assert 1 <= n <= 22


def _bootstrap_state():
    app.state.settings = app_settings
    app.state.redis = FakeRedis()
    app.state.tz = ZoneInfo("Europe/Moscow")
    app.state.email_sender = ConsoleEmailSender()


def test_matrix_public_teaser_locks_positions():
    _bootstrap_state()
    client = TestClient(app)
    r = client.post("/api/matrix/public", json={"birth_date": "15.05.1990"})
    assert r.status_code == 200
    positions = r.json()["positions"]
    assert len(positions) == 12
    open_keys = {p["key"] for p in positions if not p.get("locked")}
    assert open_keys == {"e", "a", "mission"}
    locked = [p for p in positions if p.get("locked")]
    assert locked and all("general" not in p for p in locked)
    # числа отдаются для октаграммы даже у закрытых
    assert all(1 <= p["num"] <= 22 for p in positions)


def test_matrix_interpret_requires_auth():
    _bootstrap_state()
    client = TestClient(app)
    r = client.post("/api/matrix/interpret", json={"birth_date": "15.05.1990"})
    assert r.status_code == 401
