"""Org context on every request: X-Org-Id, membership, role, disabled users
(ROLE-02, ROLE-04, ROLE-05, AUTH-03, ORG-04)."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cli import set_user_active
from app.models import AuditEvent, AuthSession, OrganizationMembership
from tests.factories import PASSWORD, headers, login_token, make_world

SETTINGS = "/api/v1/admin/settings"
MEMBERS = "/api/v1/admin/members"


def _membership_id(db: Session, org_id: uuid.UUID, user_id: uuid.UUID) -> uuid.UUID:
    return db.scalars(
        select(OrganizationMembership.id).where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.user_id == user_id,
        )
    ).one()


def test_org_endpoint_requires_x_org_id(client: TestClient, db: Session) -> None:
    make_world(db)
    token = login_token(client, "admin.a@test.local")
    resp = client.get(SETTINGS, headers=headers(token))
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "ORG_HEADER_REQUIRED"

    resp = client.get(SETTINGS, headers={**headers(token), "X-Org-Id": "not-a-uuid"})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "ORG_HEADER_INVALID"


def test_org_endpoint_requires_authentication(client: TestClient, db: Session) -> None:
    w = make_world(db)
    resp = client.get(SETTINGS, headers={"X-Org-Id": str(w.org_a.id)})
    assert resp.status_code == 401


def test_other_org_is_404_and_does_not_leak(client: TestClient, db: Session) -> None:
    w = make_world(db)
    token = login_token(client, "admin.a@test.local")
    foreign = client.get(SETTINGS, headers=headers(token, w.org_b.id))
    missing = client.get(SETTINGS, headers=headers(token, uuid.uuid4()))
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json()["error"]["code"] == missing.json()["error"]["code"] == "ORG_NOT_FOUND"
    assert w.org_b.name not in foreign.text

    # Writes to another org are refused the same way and change nothing.
    resp = client.patch(SETTINGS, headers=headers(token, w.org_b.id), json={"name": "Hacked"})
    assert resp.status_code == 404
    db.refresh(w.org_b)
    assert w.org_b.name != "Hacked"


def test_role_is_checked_per_org(client: TestClient, db: Session) -> None:
    """multi is DISPATCHER in A and CUSTOMER in B: rights of one org do not carry over."""
    w = make_world(db)
    token = login_token(client, "multi@test.local")
    for org in (w.org_a, w.org_b):
        resp = client.get(SETTINGS, headers=headers(token, org.id))
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "FORBIDDEN_ROLE"

    expected = {w.org_a.id: "DISPATCHER", w.org_b.id: "CUSTOMER"}
    for org_id, role in expected.items():
        resp = client.get(SETTINGS, headers=headers(token, org_id))
        assert resp.json()["error"]["details"]["role"] == role


def test_non_admin_roles_get_403_on_admin_endpoints(client: TestClient, db: Session) -> None:
    w = make_world(db)
    for email in ("dispatcher.a@test.local", "tech.a@test.local", "customer.a@test.local"):
        token = login_token(client, email)
        assert client.get(MEMBERS, headers=headers(token, w.org_a.id)).status_code == 403
        resp = client.patch(SETTINGS, headers=headers(token, w.org_a.id), json={"name": "X"})
        assert resp.status_code == 403
    db.refresh(w.org_a)
    assert w.org_a.name != "X"


def test_cookie_session_cannot_write_without_x_org_id(client: TestClient, db: Session) -> None:
    """CSRF guard: an unsafe cookie request without the custom header is rejected."""
    make_world(db)
    client.post("/api/v1/auth/login", json={"email": "admin.a@test.local", "password": PASSWORD})
    resp = client.patch(SETTINGS, json={"name": "From a forged form"})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "ORG_HEADER_REQUIRED"


def test_disabled_membership_blocks_that_org_immediately(client: TestClient, db: Session) -> None:
    w = make_world(db)
    admin = login_token(client, "admin.a@test.local")
    multi = login_token(client, "multi@test.local")
    mid = _membership_id(db, w.org_a.id, w.multi.id)

    resp = client.patch(
        f"{MEMBERS}/{mid}", headers=headers(admin, w.org_a.id), json={"is_active": False}
    )
    assert resp.status_code == 200

    # Same session, next request: org A is gone, org B still works (other membership).
    resp = client.get("/api/v1/me", headers=headers(multi))
    assert resp.status_code == 200
    assert [m["organization_id"] for m in resp.json()["memberships"]] == [str(w.org_b.id)]
    resp = client.get(SETTINGS, headers=headers(multi, w.org_a.id))
    assert resp.status_code == 404
    # The user still has an active membership in B, so the session was not revoked.
    assert client.get(SETTINGS, headers=headers(multi, w.org_b.id)).status_code == 403


def test_disabling_last_membership_revokes_sessions_and_blocks_login(
    client: TestClient, db: Session
) -> None:
    w = make_world(db)
    admin = login_token(client, "admin.a@test.local")
    tech = login_token(client, "tech.a@test.local")
    mid = _membership_id(db, w.org_a.id, w.technician_a.id)

    resp = client.patch(
        f"{MEMBERS}/{mid}", headers=headers(admin, w.org_a.id), json={"is_active": False}
    )
    assert resp.status_code == 200

    resp = client.get("/api/v1/me", headers=headers(tech))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "SESSION_REVOKED"

    resp = client.post(
        "/api/v1/auth/login", json={"email": "tech.a@test.local", "password": PASSWORD}
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "ACCOUNT_DISABLED"

    actions = set(
        db.scalars(select(AuditEvent.action).where(AuditEvent.organization_id == w.org_a.id))
    )
    assert {"membership.deactivated", "auth.sessions_revoked", "auth.login_failed"} <= actions


def test_globally_disabled_user_cannot_login_and_sessions_die(
    client: TestClient, db: Session
) -> None:
    w = make_world(db)
    token = login_token(client, "multi@test.local")
    revoked = set_user_active(db, "multi@test.local", active=False)
    assert revoked == 1

    resp = client.get("/api/v1/me", headers=headers(token))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "SESSION_REVOKED"
    resp = client.post(
        "/api/v1/auth/login", json={"email": "multi@test.local", "password": PASSWORD}
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "ACCOUNT_DISABLED"
    # Audit lands in both orgs of the user.
    orgs = set(
        db.scalars(
            select(AuditEvent.organization_id).where(AuditEvent.action == "user.deactivated")
        )
    )
    assert orgs == {w.org_a.id, w.org_b.id}


def test_disabled_user_with_live_session_is_rejected(client: TestClient, db: Session) -> None:
    """Even a non-revoked session stops working once users.is_active is false."""
    w = make_world(db)
    token = login_token(client, "admin.b@test.local")
    w.admin_b.is_active = False
    db.merge(w.admin_b)
    db.commit()
    assert db.scalars(select(AuthSession.revoked_at)).one() is None
    resp = client.get("/api/v1/me", headers=headers(token))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "ACCOUNT_DISABLED"
