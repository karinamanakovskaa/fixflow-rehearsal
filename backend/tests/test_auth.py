"""Login, logout, sessions and /me (AUTH-01, AUTH-02, AUTH-04, AUTH-05, SEC-03, SEC-08)."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_token
from app.models import AuditEvent, AuthSession, LoginAttempt, User
from tests.factories import PASSWORD, headers, login_token, make_world

ME = "/api/v1/me"


def test_web_login_sets_httponly_cookie_and_cookie_authenticates(
    client: TestClient, db: Session
) -> None:
    w = make_world(db)
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "Admin.A@test.local", "password": PASSWORD, "client": "web"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token"] is None  # web never sees the token
    assert body["user"]["email"] == "admin.a@test.local"
    assert [m["organization_id"] for m in body["memberships"]] == [str(w.org_a.id)]

    set_cookie = resp.headers["set-cookie"].lower()
    assert get_settings().session_cookie_name in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    # TestClient stores the cookie; /me now works without any header.
    me = client.get(ME)
    assert me.status_code == 200
    assert me.json()["user"]["id"] == str(w.admin_a.id)


def test_mobile_login_returns_bearer_token_stored_only_as_hash(
    client: TestClient, db: Session
) -> None:
    make_world(db)
    token = login_token(client, "tech.a@test.local")
    assert client.cookies.get(get_settings().session_cookie_name) is None  # no cookie
    sessions = db.scalars(select(AuthSession)).all()
    assert len(sessions) == 1
    assert sessions[0].token_hash == hash_token(token)
    assert sessions[0].token_hash != token
    assert sessions[0].client == "mobile"

    me = client.get(ME, headers=headers(token))
    assert me.status_code == 200
    assert me.json()["memberships"][0]["role"] == "TECHNICIAN"


def test_password_is_stored_as_argon2id(db: Session, client: TestClient) -> None:
    w = make_world(db)
    stored = db.scalar(select(User.password_hash).where(User.id == w.admin_a.id))
    assert stored is not None
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


def test_me_lists_memberships_of_user_in_two_orgs(client: TestClient, db: Session) -> None:
    w = make_world(db)
    token = login_token(client, "multi@test.local")
    roles = {
        m["organization_id"]: m["role"]
        for m in client.get(ME, headers=headers(token)).json()["memberships"]
    }
    assert roles == {str(w.org_a.id): "DISPATCHER", str(w.org_b.id): "CUSTOMER"}


def test_wrong_password_is_401_and_audited_without_password(
    client: TestClient, db: Session, caplog: pytest.LogCaptureFixture
) -> None:
    w = make_world(db)
    secret = "wrong-secret-value-123"
    with caplog.at_level(logging.DEBUG):
        resp = client.post(
            "/api/v1/auth/login", json={"email": "admin.a@test.local", "password": secret}
        )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert secret not in caplog.text

    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.login_failed")).all()
    assert len(events) == 1
    assert events[0].organization_id == w.org_a.id
    assert events[0].object_id == str(w.admin_a.id)
    assert events[0].after == {"email": "admin.a@test.local", "reason": "bad_credentials"}
    assert secret not in str(events[0].after)
    attempts = db.scalars(select(LoginAttempt)).all()
    assert [a.succeeded for a in attempts] == [False]


def test_unknown_email_gives_same_401_and_org_less_audit(client: TestClient, db: Session) -> None:
    make_world(db)
    resp = client.post("/api/v1/auth/login", json={"email": "ghost@test.local", "password": "x"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "INVALID_CREDENTIALS"
    event = db.scalars(select(AuditEvent)).one()
    assert event.organization_id is None
    assert event.action == "auth.login_failed"


def test_logout_revokes_session_and_audits(client: TestClient, db: Session) -> None:
    w = make_world(db)
    token = login_token(client, "admin.a@test.local")
    assert client.post("/api/v1/auth/logout", headers=headers(token)).status_code == 204

    resp = client.get(ME, headers=headers(token))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "SESSION_REVOKED"
    event = db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.logout")).one()
    assert event.organization_id == w.org_a.id


def test_web_logout_clears_cookie(client: TestClient, db: Session) -> None:
    make_world(db)
    client.post("/api/v1/auth/login", json={"email": "admin.a@test.local", "password": PASSWORD})
    assert client.get(ME).status_code == 200
    resp = client.post("/api/v1/auth/logout")
    assert resp.status_code == 204
    assert "max-age=0" in resp.headers["set-cookie"].lower()
    assert client.get(ME).status_code == 401


def test_expired_session_is_401(client: TestClient, db: Session) -> None:
    make_world(db)
    token = login_token(client, "admin.a@test.local")
    db.execute(
        update(AuthSession)
        .where(AuthSession.token_hash == hash_token(token))
        .values(
            created_at=datetime.now(UTC) - timedelta(days=2),
            expires_at=datetime.now(UTC) - timedelta(seconds=1),
        )
    )
    db.commit()
    resp = client.get(ME, headers=headers(token))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "SESSION_EXPIRED"


@pytest.mark.parametrize(
    "auth_header",
    [None, "Bearer not-a-real-token", "Bearer ", "Basic abc", "Token xyz"],
)
def test_missing_or_invalid_credentials_are_401(
    client: TestClient, db: Session, auth_header: str | None
) -> None:
    make_world(db)
    resp = client.get(ME, headers={"Authorization": auth_header} if auth_header else {})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHENTICATED"


def test_session_expiry_matches_configured_ttl(client: TestClient, db: Session) -> None:
    make_world(db)
    before = datetime.now(UTC)
    login_token(client, "admin.a@test.local")
    session = db.scalars(select(AuthSession)).one()
    ttl = timedelta(hours=get_settings().session_ttl_hours)
    assert (
        before + ttl - timedelta(minutes=1)
        < session.expires_at
        < before + ttl + timedelta(minutes=1)
    )


def test_login_from_foreign_origin_is_rejected(client: TestClient, db: Session) -> None:
    make_world(db)
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin.a@test.local", "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"
    assert db.scalars(select(AuthSession)).first() is None


def test_login_from_allowed_origin_works(client: TestClient, db: Session) -> None:
    make_world(db)
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin.a@test.local", "password": PASSWORD},
        headers={"Origin": get_settings().cors_origin_list[0]},
    )
    assert resp.status_code == 200


API_LOGIN_URL = "http://localhost:8000/api/v1/auth/login"  # Host: localhost:8000


def test_login_from_api_own_origin_works(client: TestClient, db: Session) -> None:
    """Swagger UI at http://localhost:8000/docs sends Origin http://localhost:8000."""
    make_world(db)
    assert "http://localhost:8000" not in get_settings().cors_origin_list
    resp = client.post(
        API_LOGIN_URL,
        json={"email": "admin.a@test.local", "password": PASSWORD},
        headers={"Origin": "http://localhost:8000"},
    )
    assert resp.status_code == 200
    assert resp.json()["user"]["email"] == "admin.a@test.local"


@pytest.mark.parametrize(
    "origin",
    [
        "http://evil.example",
        "http://localhost:8001",  # same host, other port
        "https://localhost:8000",  # same host and port, other scheme
        "http://localhost:8000.evil.example",
    ],
)
def test_login_from_foreign_origin_on_api_host_is_rejected(
    client: TestClient, db: Session, origin: str
) -> None:
    make_world(db)
    resp = client.post(
        API_LOGIN_URL,
        json={"email": "admin.a@test.local", "password": PASSWORD},
        headers={"Origin": origin},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"
    assert db.scalars(select(AuthSession)).first() is None


def test_logout_from_api_own_origin_works(client: TestClient, db: Session) -> None:
    make_world(db)
    token = login_token(client, "admin.a@test.local")
    resp = client.post(
        "http://localhost:8000/api/v1/auth/logout",
        headers={**headers(token), "Origin": "http://localhost:8000"},
    )
    assert resp.status_code == 204
    assert client.get(ME, headers=headers(token)).status_code == 401


def test_login_validates_input(client: TestClient, db: Session) -> None:
    resp = client.post("/api/v1/auth/login", json={"email": "not-an-email", "password": "x"})
    assert resp.status_code == 422
    resp = client.post(
        "/api/v1/auth/login", json={"email": "a@b.c", "password": "x", "client": "desktop"}
    )
    assert resp.status_code == 422
