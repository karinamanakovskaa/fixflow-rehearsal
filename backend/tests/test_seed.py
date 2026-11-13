"""Deterministic, idempotent seed (SEED-03, SEED-04 for phase 2 data)."""

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import seed_data
from app.cli import run_seed, seed_uuid
from app.models import (
    Organization,
    OrganizationMembership,
    OrgWorkingHours,
    ServiceCategory,
    TechnicianProfile,
    User,
)
from tests.factories import headers, login_token

COUNTED = (
    Organization,
    User,
    OrganizationMembership,
    OrgWorkingHours,
    ServiceCategory,
    TechnicianProfile,
)


def _counts(db: Session) -> dict[str, int]:
    return {m.__tablename__: db.scalar(select(func.count()).select_from(m)) or 0 for m in COUNTED}


def test_seed_twice_creates_no_duplicates(db: Session) -> None:
    run_seed(db)
    first = _counts(db)
    run_seed(db)
    assert _counts(db) == first
    assert first["organizations"] == len(seed_data.ORGANIZATIONS)
    assert first["users"] == len(seed_data.USERS)
    assert first["organization_memberships"] == len(seed_data.MEMBERSHIPS)


def test_seed_ids_are_deterministic(db: Session) -> None:
    run_seed(db)
    org = seed_data.ORGANIZATIONS[0]
    assert db.get(Organization, seed_uuid("org", org["key"])) is not None


def test_seed_has_every_role_per_org_and_a_multi_org_user(db: Session) -> None:
    run_seed(db)
    for org in db.scalars(select(Organization)):
        roles = set(
            db.scalars(
                select(OrganizationMembership.role).where(
                    OrganizationMembership.organization_id == org.id
                )
            )
        )
        assert roles == {"ADMIN", "DISPATCHER", "TECHNICIAN", "CUSTOMER"}
    multi = db.scalars(
        select(OrganizationMembership.user_id)
        .group_by(OrganizationMembership.user_id)
        .having(func.count(func.distinct(OrganizationMembership.role)) > 1)
    ).all()
    assert len(multi) >= 1


def test_seeded_user_can_log_in(client: TestClient, db: Session) -> None:
    run_seed(db)
    email = seed_data.USERS[0]["email"]
    token = login_token(client, email, seed_data.DEMO_PASSWORD)
    me = client.get("/api/v1/me", headers=headers(token)).json()
    org_id = me["memberships"][0]["organization_id"]
    hours = client.get("/api/v1/admin/working-hours", headers=headers(token, org_id)).json()
    assert len(hours["intervals"]) == len(seed_data.WORKING_HOURS)
