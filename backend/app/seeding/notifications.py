"""Demo notifications (SEED-01): every demo member gets a few, so the bell is never empty.

The live system creates notifications from events (`services/notifications.py`). The seed
inserts requests directly, so those hooks never fire; this step adds realistic ones for
every membership instead, linked to requests the member may see:

- customer: their own requests;
- technician: requests with their visits;
- dispatcher / admin: the newest requests of the org.

Ids and dedupe keys are deterministic (`seed:...`) and inserted with ON CONFLICT DO
NOTHING, so a second seed run adds nothing (SEED-04). The oldest one is marked read.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Assignment, Notification, ServiceRequest
from app.models.enums import RequestStatus, Role, VisitResponse
from app.seeding.base import SeedRefs, seed_uuid
from app.services.request_access import TECH_VISIBLE_ASSIGNMENT_STATUSES

PER_MEMBER = 3

# (type, title prefix) for each request status, per role group.
_CUSTOMER_TEXT: dict[str, tuple[str, str]] = {
    RequestStatus.COMPLETED.value: ("request.completed", "Work completed"),
    RequestStatus.CLOSED.value: ("request.completed", "Work completed"),
    RequestStatus.SCHEDULED.value: ("visit.scheduled", "Visit scheduled"),
    RequestStatus.ACCEPTED.value: ("visit.scheduled", "Visit scheduled"),
    RequestStatus.IN_PROGRESS.value: ("visit.scheduled", "Technician is working on"),
    RequestStatus.BLOCKED.value: ("request.blocked", "Work paused"),
    RequestStatus.REOPENED.value: ("request.reopened", "Request reopened"),
}
_TECH_TEXT: dict[str, tuple[str, str]] = {
    RequestStatus.SCHEDULED.value: ("assignment.created", "New job"),
    RequestStatus.ACCEPTED.value: ("assignment.created", "New job"),
    RequestStatus.REOPENED.value: ("request.reopened", "Rework needed"),
    RequestStatus.COMPLETED.value: ("request.completed", "Job completed"),
    RequestStatus.CLOSED.value: ("request.closed", "Job closed by the customer"),
}
_STAFF_TEXT: dict[str, tuple[str, str]] = {
    RequestStatus.SUBMITTED.value: ("request.submitted", "New request"),
    RequestStatus.BLOCKED.value: ("request.blocked", "Visit blocked"),
    RequestStatus.COMPLETED.value: ("request.completed", "Request completed"),
    RequestStatus.REOPENED.value: ("request.reopened", "Request reopened"),
}


def _requests_for(
    db: Session, refs: SeedRefs, user_key: str, org_key: str, role: str
) -> list[ServiceRequest]:
    org_id = refs.org_ids[org_key]
    stmt = select(ServiceRequest).where(ServiceRequest.organization_id == org_id)
    if role == Role.CUSTOMER.value:
        stmt = stmt.where(
            ServiceRequest.customer_membership_id == refs.membership_ids[(user_key, org_key)]
        )
    elif role == Role.TECHNICIAN.value:
        tech_id = refs.tech_ids.get((user_key, org_key))
        if tech_id is None:
            return []
        stmt = stmt.where(
            ServiceRequest.id.in_(
                select(Assignment.request_id).where(
                    Assignment.organization_id == org_id,
                    Assignment.technician_id == tech_id,
                    # Only visits that still let the technician open the request.
                    Assignment.status.in_(TECH_VISIBLE_ASSIGNMENT_STATUSES),
                )
            )
        )
    stmt = stmt.order_by(ServiceRequest.updated_at.desc(), ServiceRequest.id).limit(PER_MEMBER)
    return list(db.scalars(stmt))


def _text(role: str, req: ServiceRequest) -> tuple[str, str]:
    table = (
        _CUSTOMER_TEXT
        if role == Role.CUSTOMER.value
        else _TECH_TEXT
        if role == Role.TECHNICIAN.value
        else _STAFF_TEXT
    )
    kind, prefix = table.get(req.status, ("request.updated", "Request updated"))
    return kind, f"{prefix}: {req.title}"


def _general(role: str) -> list[tuple[str, str]]:
    """Notifications without a request, used when a member has fewer than two requests."""
    if role == Role.CUSTOMER.value:
        return [
            ("org.welcome", "Welcome to FixFlow: report a problem with the New request button"),
            ("org.info", "Tip: rate a finished visit to help us improve"),
        ]
    if role == Role.TECHNICIAN.value:
        return [
            ("org.welcome", "Welcome to FixFlow: your jobs for today are on the Jobs tab"),
            ("org.info", "Tip: notes and photos are saved offline and synced later"),
        ]
    return [
        ("inventory.low_stock", "Check stock levels: some items are at or below minimum"),
        ("org.info", "Weekly report is ready on the Reports page"),
    ]


def seed_notifications(db: Session, refs: SeedRefs, now: datetime) -> int:
    """Insert the demo notifications that do not exist yet. Flushes, never commits."""
    created = 0
    for (user_key, org_key), role in sorted(refs.roles.items()):
        org_id = refs.org_ids[org_key]
        user_id = refs.user_ids[user_key]
        items: list[tuple[str, str, uuid.UUID | None]] = [
            (*_text(role, req), req.id) for req in _requests_for(db, refs, user_key, org_key, role)
        ]
        for kind, title in _general(role):
            if len(items) >= 2:
                break
            items.append((kind, title, None))
        for index, (kind, title, request_id) in enumerate(items):
            key = f"{org_key}:{user_key}:{index}"
            # The newest first; the oldest one is already read (a mix of read/unread).
            at = now - timedelta(minutes=20 + 95 * index)
            read = index == len(items) - 1 and len(items) > 1
            new_id = db.scalar(
                insert(Notification)
                .values(
                    id=seed_uuid("notification", key),
                    organization_id=org_id,
                    recipient_user_id=user_id,
                    request_id=request_id,
                    type=kind,
                    title=title[:200],
                    payload={"seed": True},
                    read_at=at + timedelta(minutes=5) if read else None,
                    dedupe_key=f"seed:{key}",
                    created_at=at,
                )
                .on_conflict_do_nothing()
                .returning(Notification.id)
            )
            created += new_id is not None
    created += _visit_answer_notifications(db, refs, now)
    db.flush()
    return created


def _visit_answer_notifications(db: Session, refs: SeedRefs, now: datetime) -> int:
    """Phase 14: the notifications `notifications.visit_responded` would have sent for the
    seeded answers (CONFIRMED -> technician; CANNOT_ATTEND -> staff and technician)."""
    tech_user = {tech_id: user_key for (user_key, _), tech_id in refs.tech_ids.items()}
    created = 0
    for org_key, org_id in sorted(refs.org_ids.items()):
        staff = [
            u
            for (u, o), role in sorted(refs.roles.items())
            if o == org_key and role in (Role.DISPATCHER.value, Role.ADMIN.value)
        ]
        rows = db.execute(
            select(Assignment, ServiceRequest.title)
            .join(ServiceRequest, ServiceRequest.id == Assignment.request_id)
            .where(
                Assignment.organization_id == org_id,
                Assignment.is_active.is_(True),
                Assignment.customer_response.is_not(None),
            )
            .order_by(Assignment.id)
        ).all()
        for a, title in rows:
            tech = tech_user.get(a.technician_id)
            sends: list[tuple[str | None, str]]
            if a.customer_response == VisitResponse.CONFIRMED.value:
                sends = [(tech, f"Customer confirmed the visit: {title}")]
                kind = "visit.confirmed"
            else:
                sends = [(u, f"Customer asks to reschedule: {title}") for u in staff]
                sends.append((tech, f"Customer can't make the visit, wait for a new time: {title}"))
                kind = "visit.cannot_attend"
            for user_key, text in sends:
                if user_key is None:
                    continue
                key = f"{org_key}:{user_key}:visit:{a.id}"
                at = a.customer_response_at or now
                new_id = db.scalar(
                    insert(Notification)
                    .values(
                        id=seed_uuid("notification", key),
                        organization_id=org_id,
                        recipient_user_id=refs.user_ids[user_key],
                        request_id=a.request_id,
                        type=kind,
                        title=text[:200],
                        payload={"seed": True, "assignment_id": str(a.id)},
                        dedupe_key=f"seed:{key}",
                        created_at=at,
                    )
                    .on_conflict_do_nothing()
                    .returning(Notification.id)
                )
                created += new_id is not None
    return created
