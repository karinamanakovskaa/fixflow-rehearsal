"""Command line tools: `python -m app.cli <command>`.

Commands:
  seed                                  load demo data from app/seed_data.py plus the demo
                                        requests of app/seeding/scenarios.py (idempotent)
  reset-demo --yes                      DESTRUCTIVE: empty the LOCAL database and uploads,
                                        then seed again; refuses non-local databases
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
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import get_sessionmaker
from app.models import User
from app.seeding import run_seed, seed_uuid
from app.seeding.reset import NotLocalDatabaseError, is_local_database, reset_demo
from app.services import maintenance, sla
from app.services.audit import record_user_event
from app.services.auth import normalize_email, revoke_all_sessions

__all__ = ["main", "run_seed", "seed_uuid", "set_user_active"]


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
    p_reset = sub.add_parser(
        "reset-demo", help="DESTRUCTIVE: wipe the local demo database and uploads, then seed"
    )
    p_reset.add_argument("--yes", action="store_true", help="confirm that all data is deleted")
    p_active = sub.add_parser("set-user-active", help="enable/disable an account globally")
    p_active.add_argument("--email", required=True)
    p_active.add_argument("--active", required=True, type=_bool)
    p_scan = sub.add_parser("sla-scan", help="escalate overdue requests (safe to repeat)")
    p_scan.add_argument("--now", type=_aware_datetime, default=None)
    p_pm = sub.add_parser("pm-generate", help="generate due maintenance requests (safe to repeat)")
    p_pm.add_argument("--as-of", dest="as_of", type=_date, default=None)
    args = parser.parse_args(argv)

    if args.command == "reset-demo":
        url = get_settings().database_url
        if not args.yes:
            print("reset-demo deletes ALL data of the database. Re-run with --yes to confirm.")
            return 2
        if not is_local_database(url):
            print("Refusing to reset: the database is not local (localhost or compose 'db').")
            return 2
        with get_sessionmaker()() as db:
            try:
                counts = reset_demo(db, url)
            except NotLocalDatabaseError as exc:
                print(f"Refusing to reset: {exc}")
                return 2
        print("Demo reset complete:", ", ".join(f"{k}={v}" for k, v in counts.items()))
        return 0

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
