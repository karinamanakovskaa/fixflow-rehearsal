"""Helpers to arrange test data directly in the database and to sign in via the API."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from functools import lru_cache

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Asset,
    Assignment,
    CategoryRequiredSkill,
    Organization,
    OrganizationMembership,
    Property,
    RequestStatusHistory,
    ServiceCategory,
    ServiceRequest,
    Skill,
    TechnicianAvailability,
    TechnicianProfile,
    TechnicianSkill,
    User,
)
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


# --- phase 3: catalog, sites, equipment, requests, assignments --------------------------


def make_category(
    db: Session, org: Organization, name: str = "Plumbing", *, active: bool = True
) -> ServiceCategory:

    category = ServiceCategory(
        organization_id=org.id, name=name, default_duration_minutes=60, is_active=active
    )
    db.add(category)
    db.commit()
    return category


def membership_of(db: Session, org: Organization, user: User) -> OrganizationMembership:

    m = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == org.id,
            OrganizationMembership.user_id == user.id,
        )
    )
    assert m is not None
    return m


def technician_of(db: Session, org: Organization, user: User) -> TechnicianProfile:

    m = membership_of(db, org, user)
    t = db.scalar(select(TechnicianProfile).where(TechnicianProfile.membership_id == m.id))
    assert t is not None
    return t


def make_property(
    db: Session,
    org: Organization,
    customer: User | None = None,
    *,
    name: str = "Main office",
    address: str = "12 Chui Avenue, Bishkek",
) -> Property:

    prop = Property(
        organization_id=org.id,
        name=name,
        address=address,
        customer_membership_id=membership_of(db, org, customer).id if customer else None,
    )
    db.add(prop)
    db.commit()
    return prop


def make_asset(
    db: Session, prop: Property, code: str = "AC-001", *, status: str = "ACTIVE"
) -> Asset:

    asset = Asset(
        organization_id=prop.organization_id,
        property_id=prop.id,
        code=code,
        name="Air conditioner",
        asset_type="HVAC",
        status=status,
    )
    db.add(asset)
    db.commit()
    return asset


def make_request(
    db: Session,
    org: Organization,
    customer: User,
    prop: Property,
    category: ServiceCategory,
    *,
    status: str = "SUBMITTED",
    title: str = "Air conditioner leaks",
    priority: str = "NORMAL",
    asset: Asset | None = None,
) -> ServiceRequest:
    """A request inserted directly in the given status (with a creation history row)."""

    req = ServiceRequest(
        organization_id=org.id,
        title=title,
        description="Water drips from the indoor unit onto the floor.",
        category_id=category.id,
        property_id=prop.id,
        asset_id=asset.id if asset is not None else None,
        priority=priority,
        status=status,
        customer_membership_id=membership_of(db, org, customer).id,
        created_by_user_id=customer.id,
    )
    db.add(req)
    db.flush()
    db.add(
        RequestStatusHistory(
            organization_id=org.id,
            request_id=req.id,
            from_status=None,
            to_status="SUBMITTED",
            actor_user_id=customer.id,
        )
    )
    db.commit()
    return req


_slot_counter = 0


def make_assignment(
    db: Session,
    req: ServiceRequest,
    technician: TechnicianProfile,
    assigned_by: User,
    *,
    status: str = "SCHEDULED",
) -> Assignment:
    """An assignment inserted directly (the assignment API arrives in phase 4).
    Every call gets its own day so that EXCLUDE never rejects test data."""

    global _slot_counter
    _slot_counter += 1
    start = datetime(2030, 1, 1, 9, tzinfo=UTC) + timedelta(days=_slot_counter)
    assignment = Assignment(
        organization_id=req.organization_id,
        request_id=req.id,
        technician_id=technician.id,
        start_at=start,
        end_at=start + timedelta(hours=1),
        timezone="Asia/Bishkek",
        status=status,
        assigned_by_user_id=assigned_by.id,
    )
    db.add(assignment)
    db.commit()
    return assignment


# --- phase 4: skills, availability, time off ---------------------------------------------


def make_skill(db: Session, org: Organization, name: str) -> Skill:
    skill = Skill(organization_id=org.id, name=name)
    db.add(skill)
    db.commit()
    return skill


def require_skills(db: Session, category: ServiceCategory, *skills: Skill) -> None:
    for skill in skills:
        db.add(
            CategoryRequiredSkill(
                organization_id=category.organization_id,
                category_id=category.id,
                skill_id=skill.id,
            )
        )
    db.commit()


def give_skills(db: Session, technician: TechnicianProfile, *skills: Skill) -> None:
    for skill in skills:
        db.add(
            TechnicianSkill(
                organization_id=technician.organization_id,
                technician_id=technician.id,
                skill_id=skill.id,
            )
        )
    db.commit()


def set_availability(
    db: Session,
    technician: TechnicianProfile,
    intervals: list[tuple[int, str, str]] | None = None,
) -> None:
    """Weekly availability; Monday-Friday 09:00-18:00 local time by default."""
    if intervals is None:
        intervals = [(d, "09:00", "18:00") for d in range(5)]
    for weekday, start, end in intervals:
        db.add(
            TechnicianAvailability(
                organization_id=technician.organization_id,
                technician_id=technician.id,
                weekday=weekday,
                start_time=time.fromisoformat(start),
                end_time=time.fromisoformat(end),
            )
        )
    db.commit()
