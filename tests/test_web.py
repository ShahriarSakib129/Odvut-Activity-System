"""Flask website tests using the test client with mocked database and Telegram.

Live database / Telegram access is never used here. Mocking keeps the tests
fast, offline, and free of secrets.
"""
import time
import hmac
import hashlib
from unittest.mock import patch

import pytest

from activity_web.app import app, validate_telegram_init_data, score


def _fake_conn_factory(rows):
    class FakeCursor:
        def __init__(self, rows):
            self.rows = rows

        def execute(self, *a, **k):
            pass

        def fetchall(self):
            return self.rows

        def fetchone(self):
            return self.rows[0] if self.rows else None

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class FakeConn:
        def __init__(self, rows):
            self.rows = rows

        def cursor(self, *a, **k):
            return FakeCursor(self.rows)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    return lambda *a, **k: FakeConn(rows)


SAMPLE_ROWS = [
    {
        "user_id": 111, "username": "alice", "first_name": "Alice",
        "month": "2026-12", "message_count": 300, "active_days": 15,
        "activity_time_seconds": 10 * 3600,
    },
    {
        "user_id": 222, "username": "bob", "first_name": "Bob",
        "month": "2026-12", "message_count": 50, "active_days": 3,
        "activity_time_seconds": 2 * 3600,
    },
]


@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


def test_health_not_configured(client):
    with patch("activity_web.app.DATABASE_URL", None):
        r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json()["ok"] is True


def test_health_db_down_reports_unhealthy(client):
    with patch("activity_web.app.psycopg2.connect", side_effect=Exception("boom")):
        r = client.get("/health")
    assert r.status_code == 503
    assert r.get_json()["ok"] is False


def test_health_db_ok(client):
    with patch("activity_web.app.psycopg2.connect", _fake_conn_factory([])):
        r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json()["database"] == "connected"


def test_leaderboard_returns_eligible_members(client):
    with patch("activity_web.app.psycopg2.connect", _fake_conn_factory(SAMPLE_ROWS)), \
         patch("activity_web.app.telegram_file_bytes_for_user", return_value=(None, None)):
        r = client.get("/api/leaderboard?month=2026-12")
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    # Only Alice is eligible (15 >= 5 active days); Bob is not.
    names = [m["first_name"] for m in data["members"]]
    assert names == ["Alice"]
    assert data["members"][0]["score"] == score(SAMPLE_ROWS[0])


def test_leaderboard_invalid_month(client):
    with patch("activity_web.app.psycopg2.connect", _fake_conn_factory([])):
        r = client.get("/api/leaderboard?month=not-a-month")
    assert r.status_code == 400


def test_api_me_requires_init_data(client):
    r = client.get("/api/me")
    assert r.status_code == 401


def test_avatar_fallback_route(client):
    r = client.get("/avatar-fallback.svg")
    assert r.status_code == 200
    assert "svg" in r.mimetype


def test_validate_init_data_valid():
    # Use the real BOT_TOKEN the app reads at import.
    import os
    import json
    bot_token = os.getenv("ACTIVITY_BOT_TOKEN")
    # Telegram Mini App initData includes a `user` JSON field.
    data = {
        "id": "123456789",
        "first_name": "Test",
        "username": "tester",
        "auth_date": str(int(time.time())),
        "user": json.dumps({"id": "123456789", "first_name": "Test", "username": "tester"}),
    }
    items = sorted(data.items())
    check = "\n".join(f"{k}={v}" for k, v in items)
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    # Telegram sends initData with "&" separators; the data_check_string uses "\n".
    init = "&".join(f"{k}={v}" for k, v in items) + f"&hash={calc}"
    user = validate_telegram_init_data(init)
    assert user is not None
    assert user["id"] == "123456789"


def test_validate_init_data_invalid():
    assert validate_telegram_init_data("garbage=1\nhash=deadbeef") is None
    assert validate_telegram_init_data("") is None
