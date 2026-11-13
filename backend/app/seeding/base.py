"""Reference data of the demo seed: organizations, people, roles, skills, categories,
calendars, sites, equipment, stock and maintenance plans - everything listed in
`app/seed_data.py`. Pure inserts with deterministic ids; nothing is ever overwritten.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import seed_data
from app.core.security import hash_password
from app.domain.availability import local_day_bounds_utc
from app.models import (
    Asset,
    CategoryRequiredSkill,
    InventoryItem,
    MaintenancePlan,
    Organization,
    OrganizationMembership,
    OrgHoliday,
    OrgWorkingHours,
    Property,
    ServiceCategory,
    Skill,
    TechnicianAvailability,
    TechnicianProfile,
    TechnicianSkill,
    TechnicianTimeOff,
    User,
)
from app.models.enums import AssetStatus, PlanFrequency, Priority, Role
from app.services.auth import normalize_email

# Fixed namespace: the same seed key always maps to the same UUID (SEED-04).
SEED_NAMESPACE = uuid.UUID("6f1b2c1e-2d4a-4c55-9a0e-5f1f0c2b7a10")


def seed_uuid(kind: str, key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"{kind}:{key}")


def _insert_ignore(db: Session, model: type[Any], values: dict[str, Any]) -> None:
    """INSERT ... ON CONFLICT DO NOTHING: re-running the seed changes nothing."""
    db.execute(insert(model).values(**values).on_conflict_do_nothing())


def parse_time(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


@dataclass
class SeedRefs:
    """Ids of everything the reference seed created, by seed key, for the request seed."""

    org_ids: dict[str, uuid.UUID] = field(default_factory=dict)
    org_tz: dict[str, str] = field(default_factory=dict)
    user_ids: dict[str, uuid.UUID] = field(default_factory=dict)
    membership_ids: dict[tuple[str, str], uuid.UUID] = field(default_factory=dict)
    roles: dict[tuple[str, str], str] = field(default_factory=dict)
    tech_ids: dict[tuple[str, str], uuid.UUID] = field(default_factory=dict)
    skill_ids: dict[tuple[str, str], uuid.UUID] = field(default_factory=dict)
    category_ids: dict[tuple[str, str], uuid.UUID] = field(default_factory=dict)
    property_ids: dict[str, uuid.UUID] = field(default_factory=dict)
    asset_ids: dict[str, uuid.UUID] = field(default_factory=dict)
    item_ids: dict[tuple[str, str], uuid.UUID] = field(default_factory=dict)
    plan_ids: dict[str, uuid.UUID] = field(default_factory=dict)

    def first_with_role(self, org_key: str, role: Role) -> str:
        """Seed key of the first member listed in MEMBERSHIPS with `role` in the org."""
        for user_key, o, r in seed_data.MEMBERSHIPS:
            if o == org_key and r == role.value:
                return user_key
        raise LookupError(f"no {role} in {org_key}")


def _seed_people(db: Session, refs: SeedRefs) -> None:
    for org in seed_data.ORGANIZATIONS:
        _insert_ignore(
            db,
            Organization,
            {
                "id": seed_uuid("org", org["key"]),
                "name": org["name"],
                "slug": org["slug"],
                "timezone": org["timezone"],
            },
        )
        refs.org_ids[org["key"]] = db.scalars(
            select(Organization.id).where(Organization.slug == org["slug"])
        ).one()
        refs.org_tz[org["key"]] = org["timezone"]

    for org_id in refs.org_ids.values():
        has_hours = db.scalar(
            select(OrgWorkingHours.id).where(OrgWorkingHours.organization_id == org_id).limit(1)
        )
        if has_hours is None:  # never overwrite hours an admin has already edited
            for weekday, start, end in seed_data.WORKING_HOURS:
                db.add(
                    OrgWorkingHours(
                        organization_id=org_id,
                        weekday=weekday,
                        start_time=parse_time(start),
                        end_time=parse_time(end),
                    )
                )

    for org_key, day, name in seed_data.HOLIDAYS:
        _insert_ignore(
            db,
            OrgHoliday,
            {
                "id": seed_uuid("holiday", f"{org_key}:{day}"),
                "organization_id": refs.org_ids[org_key],
                "day": date.fromisoformat(day),
                "name": name,
            },
        )

    # Every seeded account gets the DEMO ONLY password (own salt per account).
    for user in seed_data.USERS:
        email = normalize_email(user["email"])
        existing = db.scalar(select(User.id).where(User.email == email))
        if existing is None:
            _insert_ignore(
                db,
                User,
                {
                    "id": seed_uuid("user", user["key"]),
                    "email": email,
                    "full_name": user["full_name"],
                    "password_hash": hash_password(seed_data.DEMO_PASSWORD),
                },
            )
            existing = db.scalars(select(User.id).where(User.email == email)).one()
        refs.user_ids[user["key"]] = existing

    for user_key, org_key, role in seed_data.MEMBERSHIPS:
        Role(role)  # fail fast on a typo in seed_data
        org_id, user_id = refs.org_ids[org_key], refs.user_ids[user_key]
        _insert_ignore(
            db,
            OrganizationMembership,
            {
                "id": seed_uuid("membership", f"{org_key}:{user_key}"),
                "organization_id": org_id,
                "user_id": user_id,
                "role": role,
            },
        )
        membership = db.scalars(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == user_id,
            )
        ).one()
        refs.membership_ids[(user_key, org_key)] = membership.id
        refs.roles[(user_key, org_key)] = membership.role
        if membership.role == Role.TECHNICIAN.value:
            _insert_ignore(
                db,
                TechnicianProfile,
                {
                    "id": seed_uuid("technician", f"{org_key}:{user_key}"),
                    "organization_id": org_id,
                    "membership_id": membership.id,
                },
            )

    for (user_key, org_key), membership_id in refs.membership_ids.items():
        tech_id = db.scalar(
            select(TechnicianProfile.id).where(TechnicianProfile.membership_id == membership_id)
        )
        if tech_id is not None:
            refs.tech_ids[(user_key, org_key)] = tech_id


def _seed_skills_and_categories(db: Session, refs: SeedRefs) -> None:
    for org_key, names in seed_data.SKILLS.items():
        org_id = refs.org_ids[org_key]
        for name in names:
            _insert_ignore(
                db,
                Skill,
                {
                    "id": seed_uuid("skill", f"{org_key}:{name}"),
                    "organization_id": org_id,
                    "name": name,
                },
            )
            refs.skill_ids[(org_key, name)] = db.scalars(
                select(Skill.id).where(Skill.organization_id == org_id, Skill.name == name)
            ).one()

    categories: list[dict[str, Any]] = seed_data.CATEGORIES  # plain data, mixed value types
    for cat in categories:
        org_id = refs.org_ids[cat["org"]]
        _insert_ignore(
            db,
            ServiceCategory,
            {
                "id": seed_uuid("category", f"{cat['org']}:{cat['name']}"),
                "organization_id": org_id,
                "name": cat["name"],
                "description": cat["description"],
                "default_duration_minutes": cat["duration_minutes"],
            },
        )
        category_id = db.scalars(
            select(ServiceCategory.id).where(
                ServiceCategory.organization_id == org_id, ServiceCategory.name == cat["name"]
            )
        ).one()
        refs.category_ids[(cat["org"], cat["name"])] = category_id
        for skill_name in cat["skills"]:
            _insert_ignore(
                db,
                CategoryRequiredSkill,
                {
                    "organization_id": org_id,
                    "category_id": category_id,
                    "skill_id": refs.skill_ids[(cat["org"], skill_name)],
                },
            )

    for user_key, org_key, names in seed_data.TECHNICIAN_SKILLS:
        for name in names:
            _insert_ignore(
                db,
                TechnicianSkill,
                {
                    "organization_id": refs.org_ids[org_key],
                    "technician_id": refs.tech_ids[(user_key, org_key)],
                    "skill_id": refs.skill_ids[(org_key, name)],
                },
            )


def _seed_technician_time(db: Session, refs: SeedRefs) -> None:
    # Weekly availability (SCHED-01): org working hours unless the seed lists an exception.
    exceptions = {(u, o): rows for u, o, rows in seed_data.TECHNICIAN_AVAILABILITY}
    for key, tech_id in refs.tech_ids.items():
        has_rows = db.scalar(
            select(TechnicianAvailability.id)
            .where(TechnicianAvailability.technician_id == tech_id)
            .limit(1)
        )
        if has_rows is not None:  # never overwrite availability an admin has edited
            continue
        for weekday, start, end in exceptions.get(key, seed_data.WORKING_HOURS):
            db.add(
                TechnicianAvailability(
                    organization_id=refs.org_ids[key[1]],
                    technician_id=tech_id,
                    weekday=weekday,
                    start_time=parse_time(start),
                    end_time=parse_time(end),
                )
            )

    # Time off: inclusive local dates -> [local midnight of the first day,
    # local midnight after the last day) in UTC.
    for user_key, org_key, first, last, reason in seed_data.TECHNICIAN_TIME_OFF:
        first_day, last_day = date.fromisoformat(first), date.fromisoformat(last)
        start_at, end_at = local_day_bounds_utc(
            first_day, (last_day - first_day).days + 1, refs.org_tz[org_key]
        )
        _insert_ignore(
            db,
            TechnicianTimeOff,
            {
                "id": seed_uuid("time_off", f"{org_key}:{user_key}:{first}"),
                "organization_id": refs.org_ids[org_key],
                "technician_id": refs.tech_ids[(user_key, org_key)],
                "start_at": start_at,
                "end_at": end_at,
                "reason": reason,
            },
        )


def _seed_sites_and_stock(db: Session, refs: SeedRefs) -> None:
    properties: list[dict[str, Any]] = seed_data.PROPERTIES
    for prop in properties:
        prop_id = seed_uuid("property", prop["key"])
        _insert_ignore(
            db,
            Property,
            {
                "id": prop_id,
                "organization_id": refs.org_ids[prop["org"]],
                "name": prop["name"],
                "address": prop["address"],
                "access_instructions": prop["contact"] or "",
                "customer_membership_id": refs.membership_ids[(prop["customer"], prop["org"])],
            },
        )
        refs.property_ids[prop["key"]] = prop_id

    assets: list[dict[str, Any]] = seed_data.ASSETS
    for asset in assets:
        AssetStatus(asset["status"])
        asset_id = seed_uuid("asset", asset["key"])
        _insert_ignore(
            db,
            Asset,
            {
                "id": asset_id,
                "organization_id": refs.org_ids[asset["org"]],
                "property_id": refs.property_ids[asset["property"]],
                "code": asset["code"],
                "name": asset["name"],
                "asset_type": asset["type"],
                "serial_number": asset["serial"],
                "installed_on": date.fromisoformat(asset["installed_on"]),
                "status": asset["status"],
                "notes": asset["notes"],
            },
        )
        refs.asset_ids[asset["key"]] = asset_id

    for org_key, code, name, unit, on_hand, threshold, price in seed_data.INVENTORY_ITEMS:
        item_id = seed_uuid("item", f"{org_key}:{code}")
        _insert_ignore(
            db,
            InventoryItem,
            {
                "id": item_id,
                "organization_id": refs.org_ids[org_key],
                "code": code,
                "name": name,
                "unit": unit,
                "on_hand": on_hand,
                "reorder_threshold": threshold,
                "unit_price_tyiyn": price,
            },
        )
        refs.item_ids[(org_key, code)] = item_id

    plans: list[dict[str, Any]] = seed_data.MAINTENANCE_PLANS
    for plan in plans:
        Priority(plan["priority"])
        PlanFrequency(plan["frequency"])
        plan_id = seed_uuid("plan", plan["key"])
        admin = refs.first_with_role(plan["org"], Role.ADMIN)
        _insert_ignore(
            db,
            MaintenancePlan,
            {
                "id": plan_id,
                "organization_id": refs.org_ids[plan["org"]],
                "asset_id": refs.asset_ids[plan["asset"]],
                "category_id": refs.category_ids[(plan["org"], plan["category"])],
                "title": plan["title"],
                "description": plan["description"],
                "priority": plan["priority"],
                "first_date": date.fromisoformat(plan["first_date"]),
                "frequency": plan["frequency"],
                "created_by_user_id": refs.user_ids[admin],
            },
        )
        refs.plan_ids[plan["key"]] = plan_id


def seed_reference_data(db: Session) -> tuple[SeedRefs, dict[str, int]]:
    """Insert everything from `seed_data`. Flushes, never commits."""
    refs = SeedRefs()
    _seed_people(db, refs)
    _seed_skills_and_categories(db, refs)
    _seed_technician_time(db, refs)
    _seed_sites_and_stock(db, refs)
    db.flush()
    counts = {
        "organizations": len(refs.org_ids),
        "users": len(refs.user_ids),
        "memberships": len(refs.membership_ids),
        "skills": len(refs.skill_ids),
        "categories": len(refs.category_ids),
        "technicians": len(refs.tech_ids),
        "time_off": len(seed_data.TECHNICIAN_TIME_OFF),
        "holidays": len(seed_data.HOLIDAYS),
        "properties": len(refs.property_ids),
        "assets": len(refs.asset_ids),
        "inventory_items": len(refs.item_ids),
        "maintenance_plans": len(refs.plan_ids),
    }
    return refs, counts
