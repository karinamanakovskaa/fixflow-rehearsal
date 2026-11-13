"""Helpers for SLA tests that need the database (phase 6a).

Times are controlled by writing SLA events with chosen `occurred_at` through the same
service the API uses (`services/sla.record`). Dates are relative to the next Monday so
the tests keep working on any day they are run.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Organization, OrgWorkingHours, ServiceRequest, SlaEvent
from app.models.enums import Priority, SlaEventKind
from app.services import sla
from tests.sched_env import next_monday

BISHKEK = ZoneInfo("Asia/Bishkek")
MONDAY = next_monday()  # 1-7 days in the future
PAST_MONDAY = MONDAY - timedelta(days=14)  # at least a week ago
FAR_MONDAY = MONDAY + timedelta(weeks=52)


def local(day: date, hhmm: str) -> datetime:
    return datetime.combine(day, time.fromisoformat(hhmm), tzinfo=BISHKEK)


def utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def office_hours(db: Session, org: Organization) -> None:
    """SLA-01 default calendar: Monday-Friday 09:00-18:00 local time."""
    for weekday in range(5):
        db.add(
            OrgWorkingHours(
                organization_id=org.id, weekday=weekday, start_time=time(9), end_time=time(18)
            )
        )
    db.commit()


def event(
    db: Session,
    req: ServiceRequest,
    kind: SlaEventKind,
    at: datetime,
    priority: Priority | None = None,
) -> None:
    if kind is SlaEventKind.STARTED and priority is None:
        priority = Priority(req.priority)
    sla.record(db, req, kind, actor_user_id=None, at=at, priority=priority)
    db.commit()


def kinds(db: Session, req: ServiceRequest) -> list[str]:
    return list(
        db.scalars(
            select(SlaEvent.kind)
            .where(SlaEvent.request_id == req.id)
            .order_by(SlaEvent.occurred_at, SlaEvent.seq)
        )
    )


def parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value is not None else None
