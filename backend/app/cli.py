"""Command line tools: `python -m app.cli <command>`.

Commands:
  seed                                  load demo data from app/seed_data.py (idempotent)
  set-user-active --email E --active B  globally enable/disable an account; disabling
                                        also revokes all of its sessions
  sla-scan [--now ISO]                  refresh SLA deadlines of open requests and create
                                        one escalation per newly overdue request (SLA-06/07);
                                        safe to repeat; --now evaluates at another moment
  pm-generate [--as-of YYYY-MM-DD]      create requests for every due maintenance occurrence
                                        up to the date, inclusive (PM-02/05); default: today
                                        in each org's timezone; never duplicates (PM-03)
"""

import argparse
import sys
import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import seed_data
from app.core.security import hash_password
from app.db import get_sessionmaker
from app.domain.availability import local_day_bounds_utc
from app.models import (
    CategoryRequiredSkill,
    Organization,
    OrganizationMembership,
    OrgWorkingHours,
    ServiceCategory,
    Skill,
    TechnicianAvailability,
    TechnicianProfile,
    TechnicianSkill,
    TechnicianTimeOff,
    User,
)
from app.models.enums import Role
from app.services import maintenance, sla
from app.services.audit import record_user_event
from app.services.auth import normalize_email, revoke_all_sessions

# Fixed namespace: the same seed key always maps to the same UUID (SEED-04).
SEED_NAMESPACE = uuid.UUID("6f1b2c1e-2d4a-4c55-9a0e-5f1f0c2b7a10")


def seed_uuid(kind: str, key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"{kind}:{key}")


def _insert_ignore(db: Session, model: type[Any], values: dict[str, Any]) -> None:
    """INSERT ... ON CONFLICT DO NOTHING: re-running the seed changes nothing."""
    db.execute(insert(model).values(**values).on_conflict_do_nothing())


def _parse_time(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def run_seed(db: Session) -> dict[str, int]:
    """Load seed_data into the database in one transaction. Returns counts of rows."""
    org_ids: dict[str, uuid.UUID] = {}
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
        org_ids[org["key"]] = db.scalars(
            select(Organization.id).where(Organization.slug == org["slug"])
        ).one()

    for org_id in org_ids.values():
        has_hours = db.scalar(
            select(OrgWorkingHours.id).where(OrgWorkingHours.organization_id == org_id).limit(1)
        )
        if has_hours is None:  # never overwrite hours an admin has already edited
            for weekday, start, end in seed_data.WORKING_HOURS:
                db.add(
                    OrgWorkingHours(
                        organization_id=org_id,
                        weekday=weekday,
                        start_time=_parse_time(start),
                        end_time=_parse_time(end),
                    )
                )

    user_ids: dict[str, uuid.UUID] = {}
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
        user_ids[user["key"]] = existing

    membership_ids: dict[tuple[str, str], uuid.UUID] = {}
    for user_key, org_key, role in seed_data.MEMBERSHIPS:
        Role(role)  # fail fast on a typo in seed_data
        org_id, user_id = org_ids[org_key], user_ids[user_key]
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
        membership_ids[(user_key, org_key)] = membership.id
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

    skill_ids: dict[tuple[str, str], uuid.UUID] = {}
    for org_key, names in seed_data.SKILLS.items():
        org_id = org_ids[org_key]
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
            skill_ids[(org_key, name)] = db.scalars(
                select(Skill.id).where(Skill.organization_id == org_id, Skill.name == name)
            ).one()

    categories: list[dict[str, Any]] = seed_data.CATEGORIES  # plain data, mixed value types
    for cat in categories:
        org_id = org_ids[cat["org"]]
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
        for skill_name in cat["skills"]:
            _insert_ignore(
                db,
                CategoryRequiredSkill,
                {
                    "organization_id": org_id,
                    "category_id": category_id,
                    "skill_id": skill_ids[(cat["org"], skill_name)],
                },
            )

    for user_key, org_key, names in seed_data.TECHNICIAN_SKILLS:
        org_id = org_ids[org_key]
        tech_id = db.scalars(
            select(TechnicianProfile.id).where(
                TechnicianProfile.membership_id == membership_ids[(user_key, org_key)]
            )
        ).one()
        for name in names:
            _insert_ignore(
                db,
                TechnicianSkill,
                {
                    "organization_id": org_id,
                    "technician_id": tech_id,
                    "skill_id": skill_ids[(org_key, name)],
                },
            )

    tech_ids: dict[tuple[str, str], uuid.UUID] = {}
    for (user_key, org_key), membership_id in membership_ids.items():
        tech_id = db.scalar(
            select(TechnicianProfile.id).where(TechnicianProfile.membership_id == membership_id)
        )
        if tech_id is not None:
            tech_ids[(user_key, org_key)] = tech_id

    # Weekly availability (SCHED-01): org working hours unless the seed lists an exception.
    exceptions = {(u, o): rows for u, o, rows in seed_data.TECHNICIAN_AVAILABILITY}
    for key, tech_id in tech_ids.items():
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
                    organization_id=org_ids[key[1]],
                    technician_id=tech_id,
                    weekday=weekday,
                    start_time=_parse_time(start),
                    end_time=_parse_time(end),
                )
            )

    # Time off: inclusive local dates -> [local midnight of the first day,
    # local midnight after the last day) in UTC.
    org_tz = {org["key"]: org["timezone"] for org in seed_data.ORGANIZATIONS}
    for user_key, org_key, first, last, reason in seed_data.TECHNICIAN_TIME_OFF:
        first_day, last_day = date.fromisoformat(first), date.fromisoformat(last)
        start_at, end_at = local_day_bounds_utc(
            first_day, (last_day - first_day).days + 1, org_tz[org_key]
        )
        _insert_ignore(
            db,
            TechnicianTimeOff,
            {
                "id": seed_uuid("time_off", f"{org_key}:{user_key}:{first}"),
                "organization_id": org_ids[org_key],
                "technician_id": tech_ids[(user_key, org_key)],
                "start_at": start_at,
                "end_at": end_at,
                "reason": reason,
            },
        )

    db.commit()
    return {
        "organizations": len(org_ids),
        "users": len(user_ids),
        "memberships": len(membership_ids),
        "skills": len(skill_ids),
        "categories": len(seed_data.CATEGORIES),
        "technicians": len(tech_ids),
        "time_off": len(seed_data.TECHNICIAN_TIME_OFF),
    }


def set_user_active(db: Session, email: str, active: bool) -> int:
    """Global account switch (no org admin can do this, ORG-04). Returns revoked count."""
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        raise SystemExit(f"No user with email {email!r}")
    revoked = 0
    if not active:
        revoked = revoke_all_sessions(
            db,
            user_id=user.id,
            reason="user_disabled",
            actor_user_id=None,
            request_id=None,
            ip=None,
        )
    if user.is_active != active:
        record_user_event(
            db,
            user_id=user.id,
            actor_user_id=None,
            action="user.activated" if active else "user.deactivated",
            after={"is_active": active, "source": "cli"},
        )
    user.is_active = active
    db.commit()
    return revoked


def _bool(value: str) -> bool:
    lowered = value.lower()
    if lowered in {"true", "1", "yes"}:
        return True
    if lowered in {"false", "0", "no"}:
        return False
    raise argparse.ArgumentTypeError("expected true or false")


def _aware_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected an ISO date-time") from exc
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("give a timezone offset, e.g. 2026-11-20T12:00:00+06:00")
    return parsed


def _date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a date YYYY-MM-DD") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("seed", help="load demo data (safe to repeat)")
    p_active = sub.add_parser("set-user-active", help="enable/disable an account globally")
    p_active.add_argument("--email", required=True)
    p_active.add_argument("--active", required=True, type=_bool)
    p_scan = sub.add_parser("sla-scan", help="escalate overdue requests (safe to repeat)")
    p_scan.add_argument("--now", type=_aware_datetime, default=None)
    p_pm = sub.add_parser("pm-generate", help="generate due maintenance requests (safe to repeat)")
    p_pm.add_argument("--as-of", dest="as_of", type=_date, default=None)
    args = parser.parse_args(argv)

    with get_sessionmaker()() as db:
        if args.command == "seed":
            counts = run_seed(db)
            print("Seed complete:", ", ".join(f"{k}={v}" for k, v in counts.items()))
        elif args.command == "set-user-active":
            revoked = set_user_active(db, args.email, args.active)
            print(f"User {args.email}: is_active={args.active}, sessions revoked={revoked}")
        elif args.command == "sla-scan":
            result = sla.scan(db, args.now)
            print(
                f"SLA scan: organizations={result.organizations}, checked={result.checked}, "
                f"overdue={result.overdue}, escalated={result.escalated}"
            )
        elif args.command == "pm-generate":
            pm = maintenance.generate_all(db, args.as_of)
            print(
                f"PM generation (as of {args.as_of or 'today per org'}): "
                f"organizations={pm.organizations}, plans={pm.plans_checked}, "
                f"created={pm.created}, already_existing={pm.already_existing}, "
                f"skipped={len(pm.skipped)}"
            )
            for skipped in pm.skipped:
                print(f"  skipped plan {skipped.plan_id}: {skipped.reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
