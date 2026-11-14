"""Stored notifications (COMM-03/04).

A notification belongs to one recipient inside one org. It is created in the SAME
transaction as the change it reports (assignment, decline, estimate decision, completion,
rework, low stock), so either both exist or neither does (API-05). After the commit,
PostgreSQL delivers a `notification.created` event to the recipient's live stream.

Rules:
- recipients must hold an active membership in the org of the change;
- the person who made the change is never notified about it;
- `dedupe_key` + UNIQUE(organization_id, recipient_user_id, dedupe_key) turns a repeated
  event into a no-op (used by the SLA escalation, `sla_escalated`).
"""

import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.models import (
    Assignment,
    Estimate,
    InventoryItem,
    Notification,
    OrganizationMembership,
    ServiceRequest,
    User,
)
from app.models.enums import Role
from app.schemas.common import PageParams
from app.schemas.notifications import NotificationOut, NotificationPage, ReadAllOut
from app.services import events
from app.services.common import count_and_page

AssignmentEvent = Literal[
    "assignment.created",
    "assignment.rescheduled",
    "assignment.unassigned",
    "assignment.declined",
]

STAFF_ROLES = (Role.DISPATCHER.value, Role.ADMIN.value)


# --- creating ----------------------------------------------------------------------------------


def notify(
    db: Session,
    ctx: OrgContext,
    recipients: Iterable[uuid.UUID | None],
    notification_type: str,
    title: str,
    *,
    request: ServiceRequest | None = None,
    payload: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
) -> list[uuid.UUID]:
    """Insert one notification per recipient (not the actor, active members only).

    Does not commit: it is part of the caller's transaction. Returns the new ids.
    """
    return notify_in_org(
        db,
        ctx.org_id,
        ctx.user_id,
        recipients,
        notification_type,
        title,
        request=request,
        payload=payload,
        dedupe_key=dedupe_key,
    )


def notify_in_org(
    db: Session,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    recipients: Iterable[uuid.UUID | None],
    notification_type: str,
    title: str,
    *,
    request: ServiceRequest | None = None,
    payload: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
) -> list[uuid.UUID]:
    """`notify()` without a logged-in caller (e.g. the `sla-scan` command: no actor)."""
    wanted = {r for r in recipients if r is not None and r != actor_user_id}
    if not wanted:
        return []
    active = set(
        db.scalars(
            select(OrganizationMembership.user_id)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id.in_(wanted),
                OrganizationMembership.is_active.is_(True),
                User.is_active.is_(True),
            )
        )
    )
    body = {k: str(v) if isinstance(v, uuid.UUID) else v for k, v in (payload or {}).items()}
    created: list[uuid.UUID] = []
    for user_id in sorted(active):
        new_id = db.scalar(
            insert(Notification)
            .values(
                organization_id=organization_id,
                recipient_user_id=user_id,
                request_id=request.id if request is not None else None,
                type=notification_type,
                title=title[:200],
                payload=body,
                dedupe_key=dedupe_key,
            )
            .on_conflict_do_nothing(
                index_elements=["organization_id", "recipient_user_id", "dedupe_key"]
            )
            .returning(Notification.id)
        )
        if new_id is None:
            continue  # same dedupe_key already notified this user
        created.append(new_id)
        events.publish(
            db,
            organization_id,
            "notification.created",
            recipient_user_id=user_id,
            request_id=request.id if request is not None else None,
            data={"notification_id": str(new_id), "type": notification_type},
        )
    return created


def staff_user_ids(db: Session, organization_id: uuid.UUID, *roles: str) -> list[uuid.UUID]:
    """Active dispatchers/admins of the org (or only the given roles)."""
    return list(
        db.scalars(
            select(OrganizationMembership.user_id).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.role.in_(roles or STAFF_ROLES),
                OrganizationMembership.is_active.is_(True),
            )
        )
    )


def _customer_user_id(db: Session, request: ServiceRequest) -> uuid.UUID | None:
    if request.customer_membership_id is None:
        return None
    return db.scalar(
        select(OrganizationMembership.user_id).where(
            OrganizationMembership.id == request.customer_membership_id
        )
    )


def _visit_payload(assignment: Assignment | None) -> dict[str, Any]:
    if assignment is None:
        return {}
    return {
        "assignment_id": assignment.id,
        "start_at": assignment.start_at.isoformat(),
        "end_at": assignment.end_at.isoformat(),
    }


# --- hooks called by the services --------------------------------------------------------------


def assignment_event(
    db: Session,
    ctx: OrgContext,
    event: AssignmentEvent,
    request: ServiceRequest,
    assignment: Assignment | None,
    *,
    previous: Assignment | None = None,
) -> None:
    """An assignment changed (SCHED-05, LIFE-03). Same transaction as the change.

    - created: the technician gets the job, the customer learns the visit time;
    - rescheduled: the (new) technician, the previous one if the technician changed, and
      the customer;
    - unassigned: the technician who lost the job;
    - declined: dispatchers and admins, who must reassign the request.
    """
    tech = (
        events.technician_user_id(db, assignment.technician_id) if assignment is not None else None
    )
    customer = _customer_user_id(db, request)
    base = {"request_title": request.title, **_visit_payload(assignment)}
    title = request.title
    if event == "assignment.created":
        notify(db, ctx, [tech], event, f"New job: {title}", request=request, payload=base)
        notify(
            db,
            ctx,
            [customer],
            "visit.scheduled",
            f"Visit scheduled: {title}",
            request=request,
            payload=base,
        )
    elif event == "assignment.rescheduled":
        old_tech = (
            events.technician_user_id(db, previous.technician_id) if previous is not None else None
        )
        notify(db, ctx, [tech], event, f"Visit rescheduled: {title}", request=request, payload=base)
        if old_tech is not None and old_tech != tech:
            notify(
                db,
                ctx,
                [old_tech],
                "assignment.unassigned",
                f"Job reassigned: {title}",
                request=request,
                payload={"request_title": title},
            )
        notify(
            db,
            ctx,
            [customer],
            "visit.rescheduled",
            f"Visit moved: {title}",
            request=request,
            payload=base,
        )
    elif event == "assignment.unassigned":
        notify(db, ctx, [tech], event, f"Job removed: {title}", request=request, payload=base)
    elif event == "assignment.declined":
        notify(
            db,
            ctx,
            staff_user_ids(db, ctx.org_id),
            event,
            f"Technician declined: {title}",
            request=request,
            payload={**base, "reason": assignment.ended_reason if assignment else None},
        )
    events.request_changed(db, request, event)


def visit_responded(
    db: Session, ctx: OrgContext, request: ServiceRequest, assignment: Assignment
) -> None:
    """Phase 14: the customer answered a planned visit. Same transaction as the answer.

    - CONFIRMED: the assigned technician (the visit will happen as planned);
    - CANNOT_ATTEND: dispatchers and admins (they must move the visit) and the assigned
      technician (do not drive to an empty site, wait for a new time).
    """
    tech = events.technician_user_id(db, assignment.technician_id)
    payload = {
        "request_title": request.title,
        **_visit_payload(assignment),
        "response": assignment.customer_response,
        "window_start_at": (
            assignment.customer_window_start_at.isoformat()
            if assignment.customer_window_start_at
            else None
        ),
        "window_end_at": (
            assignment.customer_window_end_at.isoformat()
            if assignment.customer_window_end_at
            else None
        ),
        "comment": assignment.customer_response_comment,
    }
    title = request.title[:120]
    if assignment.customer_response == "CONFIRMED":
        notify(
            db,
            ctx,
            [tech],
            "visit.confirmed",
            f"Customer confirmed the visit: {title}",
            request=request,
            payload=payload,
        )
    else:
        notify(
            db,
            ctx,
            staff_user_ids(db, ctx.org_id),
            "visit.cannot_attend",
            f"Customer asks to reschedule: {title}",
            request=request,
            payload=payload,
        )
        notify(
            db,
            ctx,
            [tech],
            "visit.cannot_attend",
            f"Customer can't make the visit, wait for a new time: {title}",
            request=request,
            payload=payload,
        )
    events.request_changed(db, request, "visit.responded")


def estimate_decided(
    db: Session, ctx: OrgContext, request: ServiceRequest, estimate: Estimate
) -> None:
    """The customer approved or rejected an estimate version (COMM-03)."""
    recipients: list[uuid.UUID | None] = [
        *staff_user_ids(db, ctx.org_id),
        events.technician_user_of_request(db, request),
    ]
    notify(
        db,
        ctx,
        recipients,
        f"estimate.{estimate.status.lower()}",
        f"Estimate v{estimate.version} {estimate.status.lower()}: {request.title}",
        request=request,
        payload={
            "estimate_id": estimate.id,
            "version": estimate.version,
            "status": estimate.status,
            "reason": estimate.rejection_reason,
        },
    )
    events.request_changed(db, request, f"estimate.{estimate.status.lower()}")


def estimate_submitted(
    db: Session, ctx: OrgContext, request: ServiceRequest, estimate: Estimate
) -> None:
    """A new estimate version waits for the customer's decision."""
    notify(
        db,
        ctx,
        [_customer_user_id(db, request)],
        "estimate.awaiting_approval",
        f"Estimate v{estimate.version} awaits your approval: {request.title}",
        request=request,
        payload={"estimate_id": estimate.id, "version": estimate.version},
    )
    events.request_changed(db, request, "estimate.submitted")


def request_transitioned(
    db: Session, ctx: OrgContext, request: ServiceRequest, from_status: str
) -> None:
    """After any status change: completion and rework notify people (COMM-03); every
    change is announced on the live stream."""
    payload = {"request_title": request.title, "from_status": from_status}
    if request.status == "COMPLETED":
        notify(
            db,
            ctx,
            [_customer_user_id(db, request), *staff_user_ids(db, ctx.org_id)],
            "request.completed",
            f"Work completed: {request.title}",
            request=request,
            payload=payload,
        )
    elif request.status == "REOPENED":
        notify(
            db,
            ctx,
            staff_user_ids(db, ctx.org_id),
            "request.reopened",
            f"Rework requested: {request.title}",
            request=request,
            payload=payload,
        )
    events.request_changed(db, request, f"status.{request.status}")


def sla_escalated(
    db: Session, request: ServiceRequest, due_at: datetime, *, now: datetime
) -> list[uuid.UUID]:
    """SLA-06: the request went overdue for the first time -> dispatchers and admins.

    The caller (`services/sla.scan`) runs this only after it inserted the request's single
    `sla_escalations` row; `dedupe_key` is a second guard per recipient.
    """
    created = notify_in_org(
        db,
        request.organization_id,
        None,
        staff_user_ids(db, request.organization_id),
        "sla.overdue",
        f"SLA overdue: {request.title}",
        request=request,
        payload={
            "request_title": request.title,
            "priority": request.priority,
            "due_at": due_at.isoformat(),
            "detected_at": now.isoformat(),
        },
        dedupe_key=f"sla_overdue:{request.id}",
    )
    events.request_changed(db, request, "sla.overdue")
    return created


def low_stock(db: Session, ctx: OrgContext, item: InventoryItem, on_hand_after: int) -> None:
    """A write-off moved an item to or below its reorder threshold: tell the admins (INV-06).

    Called only when this write-off crossed the threshold, so admins get one notification
    per crossing; a restock above the threshold re-arms it.
    """
    notify(
        db,
        ctx,
        staff_user_ids(db, ctx.org_id, Role.ADMIN.value),
        "inventory.low_stock",
        f"Low stock: {item.name} ({on_hand_after} {item.unit} left)",
        payload={
            "item_id": item.id,
            "code": item.code,
            "on_hand": on_hand_after,
            "reorder_threshold": item.reorder_threshold,
        },
    )


# --- reading -----------------------------------------------------------------------------------


def _out(n: Notification) -> NotificationOut:
    return NotificationOut(
        id=n.id,
        type=n.type,
        title=n.title,
        request_id=n.request_id,
        payload=n.payload,
        created_at=n.created_at,
        read_at=n.read_at,
    )


def _own(ctx: OrgContext):
    return (
        Notification.organization_id == ctx.org_id,
        Notification.recipient_user_id == ctx.user_id,
    )


def unread_count(db: Session, ctx: OrgContext) -> int:
    return db.scalar(select(func.count()).where(*_own(ctx), Notification.read_at.is_(None))) or 0


def list_notifications(
    db: Session, ctx: OrgContext, page: PageParams, *, unread_only: bool
) -> NotificationPage:
    """The caller's notifications in this org, newest first (COMM-04)."""
    stmt = select(Notification).where(*_own(ctx))
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    stmt = stmt.order_by(Notification.created_at.desc(), Notification.id.desc())
    total, stmt = count_and_page(db, stmt, page)
    items = [_out(n) for n in db.scalars(stmt)]
    return NotificationPage(
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        unread_count=unread_count(db, ctx),
    )


def mark_read(db: Session, ctx: OrgContext, notification_id: uuid.UUID) -> NotificationOut:
    """Idempotent: the first call sets `read_at`, repeats keep the original time.

    Another user's notification (even in the same org) or another org's -> 404.
    """
    row = db.scalar(
        update(Notification)
        .where(Notification.id == notification_id, *_own(ctx))
        .values(read_at=func.coalesce(Notification.read_at, func.now()))
        .returning(Notification)
        .execution_options(populate_existing=True)
    )
    if row is None:
        db.rollback()
        raise ApiError(404, "NOTIFICATION_NOT_FOUND", "Notification not found")
    out = _out(row)
    db.commit()
    return out


def mark_all_read(db: Session, ctx: OrgContext) -> ReadAllOut:
    changed = db.execute(
        update(Notification)
        .where(*_own(ctx), Notification.read_at.is_(None))
        .values(read_at=func.now())
        .returning(Notification.id)
    ).all()
    db.commit()
    return ReadAllOut(marked_read=len(changed), unread_count=unread_count(db, ctx))
