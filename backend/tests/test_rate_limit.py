"""Login rate limit stored in the database (SEC-03, AUTH-05)."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.main import app
from app.models import AuditEvent, LoginAttempt
from tests.conftest import TEST_CLIENT_IP
from tests.factories import PASSWORD, make_world

LOGIN = "/api/v1/auth/login"


def _fail(client: TestClient, email: str) -> int:
    return client.post(LOGIN, json={"email": email, "password": "wrong-password"}).status_code


def test_too_many_failures_block_even_the_correct_password(client: TestClient, db: Session) -> None:
    make_world(db)
    limit = get_settings().login_rate_limit_per_email
    assert [_fail(client, "admin.a@test.local") for _ in range(limit)] == [401] * limit

    resp = client.post(LOGIN, json={"email": "admin.a@test.local", "password": PASSWORD})
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "RATE_LIMITED"
    assert resp.json()["error"]["details"]["retry_after_seconds"] > 0

    # The counter lives in PostgreSQL, so every API worker sees it.
    failed = db.scalar(
        select(func.count()).select_from(LoginAttempt).where(LoginAttempt.succeeded.is_(False))
    )
    assert failed == limit + 1
    assert db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(AuditEvent.action == "auth.login_rate_limited")
    )

    # Another account is not affected by this email's failures.
    other = client.post(LOGIN, json={"email": "admin.b@test.local", "password": PASSWORD})
    assert other.status_code == 200


def test_failures_outside_the_window_do_not_count(client: TestClient, db: Session) -> None:
    make_world(db)
    limit = get_settings().login_rate_limit_per_email
    for _ in range(limit):
        _fail(client, "admin.a@test.local")
    db.execute(
        update(LoginAttempt).values(
            created_at=func.now()
            - func.make_interval(0, 0, 0, 0, 0, get_settings().login_rate_window_minutes + 1)
        )
    )
    db.commit()
    resp = client.post(LOGIN, json={"email": "admin.a@test.local", "password": PASSWORD})
    assert resp.status_code == 200


def test_per_ip_limit_across_many_emails(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_world(db)
    monkeypatch.setattr(get_settings(), "login_rate_limit_per_ip", 3)
    for i in range(3):
        assert _fail(client, f"nobody{i}@test.local") == 401
    resp = client.post(LOGIN, json={"email": "admin.a@test.local", "password": PASSWORD})
    assert resp.status_code == 429
    ips = set(db.scalars(select(LoginAttempt.ip)))
    assert {str(ip) for ip in ips} == {TEST_CLIENT_IP}


def test_concurrent_guesses_cannot_exceed_the_limit(client: TestClient, db: Session) -> None:
    """Parallel requests with separate DB connections: the advisory lock serializes them."""
    make_world(db)
    limit = get_settings().login_rate_limit_per_email
    attempts = limit * 3

    def guess(_: int) -> int:
        with TestClient(app, client=(TEST_CLIENT_IP, 50001)) as c:
            return _fail(c, "admin.a@test.local")

    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(guess, range(attempts)))

    assert codes.count(401) == limit
    assert codes.count(429) == attempts - limit
