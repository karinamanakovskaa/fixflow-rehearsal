"""Helpers to arrange test data directly in the database and to sign in via the API."""

import uuid
from dataclasses import dataclass
from functools import lru_cache

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Organization, OrganizationMembership, TechnicianProfile, User
from app.models.enums import Role

PASSWORD = "correct-horse-42"  # test-only


@lru_cache
def _password_hash() -> str:
    # argon2 is slow on purpose; hash the shared test password once.
    return hash_password(PASSWORD)


def make_org(db: Session, slug: str, name: str | None = None) -> Organization:
    org = Organization(name=name or slug.title(), slug=slug)
    db.add(org)
    db.commit()
    return org


def make_user(db: Session, email: str, *, active: bool = True) -> User:
    user = User(
        email=email.lower(),
        full_name=email.split("@")[0],
        password_hash=_password_hash(),
        is_active=active,
    )
    db.add(user)
    db.commit()
    return user


def add_member(
    db: Session, org: Organization, user: User, role: Role, *, active: bool = True
) -> OrganizationMembership:
    membership = OrganizationMembership(
        organization_id=org.id, user_id=user.id, role=role.value, is_active=active
    )
    db.add(membership)
    db.flush()
    if role is Role.TECHNICIAN:
        db.add(TechnicianProfile(organization_id=org.id, membership_id=membership.id))
    db.commit()
    return membership


def login_token(client: TestClient, email: str, password: str = PASSWORD) -> str:
    resp = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password, "client": "mobile"}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def headers(token: str, org_id: uuid.UUID | None = None) -> dict[str, str]:
    h = {"Authorization": f"Bearer {token}"}
    if org_id is not None:
        h["X-Org-Id"] = str(org_id)
    return h


@dataclass
class World:
    """Two organizations with one user per role, plus a user in both orgs."""

    org_a: Organization
    org_b: Organization
    admin_a: User
    dispatcher_a: User
    technician_a: User
    customer_a: User
    admin_b: User
    multi: User  # DISPATCHER in A, CUSTOMER in B


def make_world(db: Session) -> World:
    org_a = make_org(db, "org-a")
    org_b = make_org(db, "org-b")
    w = World(
        org_a=org_a,
        org_b=org_b,
        admin_a=make_user(db, "admin.a@test.local"),
        dispatcher_a=make_user(db, "dispatcher.a@test.local"),
        technician_a=make_user(db, "tech.a@test.local"),
        customer_a=make_user(db, "customer.a@test.local"),
        admin_b=make_user(db, "admin.b@test.local"),
        multi=make_user(db, "multi@test.local"),
    )
    add_member(db, org_a, w.admin_a, Role.ADMIN)
    add_member(db, org_a, w.dispatcher_a, Role.DISPATCHER)
    add_member(db, org_a, w.technician_a, Role.TECHNICIAN)
    add_member(db, org_a, w.customer_a, Role.CUSTOMER)
    add_member(db, org_b, w.admin_b, Role.ADMIN)
    add_member(db, org_a, w.multi, Role.DISPATCHER)
    add_member(db, org_b, w.multi, Role.CUSTOMER)
    return w
