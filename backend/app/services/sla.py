"""SLA clock of service requests (SLA-01..07). The only module that writes SLA data.

- Truth: append-only `sla_events` + the org calendar (working hours, holidays, timezone).
  The math is in `domain/sla.py` (pure functions).
- Cache: `service_requests.sla_*` (deadline, AT_RISK moment, paused/stopped, frozen
  result). It is rewritten after every SLA event and after every calendar change, so SQL
  can filter and sort by it. For a running or paused clock the cached moments do not
  depend on the current time, so the cache never goes stale just because time passes.
- Every function here is called inside the caller's transaction, after the caller locked
  the request row (`SELECT ... FOR UPDATE`); nothing here commits, except `scan()`.

Hooks: request created -> STARTED; priority changed (triage) -> PRIORITY_CHANGED;
estimate submitted / decided / withdrawn -> PAUSED / RESUMED (`sync_estimate_pause`);
COMPLETED or CANCELED -> STOPPED; COMPLETED -> REOPENED -> REOPENED. A reschedule
(through TRIAGED) writes nothing: the SLA belongs to the request, not to a visit.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, and_, case, exists, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.domain import sla as d
from app.models import (
    Assignment,
    Estimate,
    Organization,
    OrganizationMembership,
    OrgHoliday,
    OrgWorkingHours,
    Property,
    ServiceRequest,
    SlaEscalation,
    SlaEvent,
    TechnicianProfile,
    User,
)
from app.models.enums import (
    EstimateStatus,
    Priority,
    RequestStatus,
    SlaEventKind,
    SlaStatus,
)
from app.schemas.common import Page, PageParams
from app.schemas.sla import OverdueItem, ScanResult, SlaEventOut, SlaOut
from app.services import notifications
from app.services.audit import record_audit
from app.services.common import count_and_page, utcnow

# Requests whose clock may still run. COMPLETED is closed for the SLA until REOPENED.
CLOSED_STATUSES = (RequestStatus.COMPLETED, RequestStatus.CLOSED, RequestStatus.CANCELED)


# --- loading ---------------------------------------------------------------------------------


def load_calendar(db: Session, organization_id: uuid.UUID) -> d.WorkCalendar:
    org = db.get(Organization, organization_id)
    if org is None:
        raise LookupError(f"organization {organization_id} not found")
    hours = db.execute(
        select(OrgWorkingHours.weekday, OrgWorkingHours.start_time, OrgWorkingHours.end_time).where(
            OrgWorkingHours.organization_id == organization_id
        )
    ).all()
    holidays = db.scalars(
        select(OrgHoliday.day).where(OrgHoliday.organization_id == organization_id)
    )
    return d.WorkCalendar.build(org.timezone, [tuple(row) for row in hours], holidays)


def load_events(db: Session, req: ServiceRequest) -> list[d.SlaEvent]:
    """Events of the request in order. A request without a STARTED event (created before
    the SLA existed, or directly in tests) starts at its creation time."""
    rows = db.scalars(
        select(SlaEvent)
        .where(SlaEvent.organization_id == req.organization_id, SlaEvent.request_id == req.id)
        .order_by(SlaEvent.occurred_at, SlaEvent.seq)
    ).all()
    events = [
        d.SlaEvent(
            SlaEventKind(r.kind), r.occurred_at, Priority(r.priority) if r.priority else None
        )
        for r in rows
    ]
    if not events or events[0].kind is not SlaEventKind.STARTED:
        events.insert(0, d.SlaEvent(SlaEventKind.STARTED, req.created_at, Priority(req.priority)))
    return events


# --- writing ---------------------------------------------------------------------------------


def refresh(
    db: Session,
    req: ServiceRequest,
    *,
    cal: d.WorkCalendar | None = None,
    now: datetime | None = None,
) -> d.SlaState:
    """Recompute the SLA of `req` and write the cache columns."""
    state = d.evaluate(
        cal or load_calendar(db, req.organization_id), load_events(db, req), now or utcnow()
    )
    req.sla_due_at = state.due_at
    req.sla_at_risk_at = state.at_risk_at
    req.sla_paused_at = state.paused_since
    if state.stopped_at is None:
        req.sla_final_status = None
        req.sla_final_remaining_seconds = None
    elif req.sla_stopped_at != state.stopped_at or req.sla_final_status is None:
        # Freeze the result once, at the stop (SLA-05). Later events or calendar edits
        # never change it, until the request is reopened.
        req.sla_final_status = state.status.value
        req.sla_final_remaining_seconds = int(state.remaining.total_seconds())
    req.sla_stopped_at = state.stopped_at
    return state


def record(
    db: Session,
    req: ServiceRequest,
    kind: SlaEventKind,
    *,
    actor_user_id: uuid.UUID | None,
    at: datetime | None = None,
    priority: Priority | None = None,
    details: dict[str, Any] | None = None,
) -> d.SlaState:
    """Append one SLA event and refresh the cache. The caller has locked `req`."""
    db.add(
        SlaEvent(
            organization_id=req.organization_id,
            request_id=req.id,
            kind=kind.value,
            occurred_at=at or utcnow(),
            priority=priority.value if priority is not None else None,
            actor_user_id=actor_user_id,
            details=details or {},
        )
    )
    db.flush()
    return refresh(db, req)


def start(db: Session, req: ServiceRequest, *, actor_user_id: uuid.UUID | None) -> d.SlaState:
    """SLA-02: the budget starts when the request is created."""
    db.flush()
    return record(
        db,
        req,
        SlaEventKind.STARTED,
        actor_user_id=actor_user_id,
        at=req.created_at,
        priority=Priority(req.priority),
    )


def priority_changed(
    db: Session, req: ServiceRequest, old: str, *, actor_user_id: uuid.UUID, reason: str
) -> None:
    """SLA-05: new budget, used working time stays."""
    if old == req.priority:
        return
    record(
        db,
        req,
        SlaEventKind.PRIORITY_CHANGED,
        actor_user_id=actor_user_id,
        priority=Priority(req.priority),
        details={"from": old, "reason": reason},
    )


def status_changed(
    db: Session,
    req: ServiceRequest,
    from_status: str,
    *,
    actor_user_id: uuid.UUID,
    at: datetime,
) -> None:
    """Completion and cancellation stop the clock; rework (REOPENED) continues it."""
    to_status = req.status
    if to_status in (RequestStatus.COMPLETED, RequestStatus.CANCELED):
        kind = SlaEventKind.STOPPED
    elif from_status == RequestStatus.COMPLETED and to_status == RequestStatus.REOPENED:
        kind = SlaEventKind.REOPENED
    else:
        return  # e.g. TRIAGED <-> SCHEDULED (reschedule) never touches the SLA
    record(
        db,
        req,
        kind,
        actor_user_id=actor_user_id,
        at=at,
        details={"from_status": from_status, "to_status": to_status},
    )


def sync_estimate_pause(db: Session, req: ServiceRequest, *, actor_user_id: uuid.UUID) -> None:
    """SLA-03: paused exactly while an estimate of the request is AWAITING_APPROVAL.

    Called after submit, decision and withdrawal (request row locked by the caller), so
    replacing a waiting version by a newer one keeps one continuous pause.
    """
    db.flush()
    awaiting = db.scalar(
        select(
            exists().where(
                Estimate.organization_id == req.organization_id,
                Estimate.request_id == req.id,
                Estimate.status == EstimateStatus.AWAITING_APPROVAL.value,
            )
        )
    )
    paused = d.replay(load_events(db, req)).paused_since is not None
    if awaiting and not paused:
        record(db, req, SlaEventKind.PAUSED, actor_user_id=actor_user_id)
    elif not awaiting and paused:
        record(db, req, SlaEventKind.RESUMED, actor_user_id=actor_user_id)


def _open_requests(organization_id: uuid.UUID):
    return select(ServiceRequest).where(
        ServiceRequest.organization_id == organization_id,
        ServiceRequest.status.not_in([s.value for s in CLOSED_STATUSES]),
    )


def refresh_open(db: Session, organization_id: uuid.UUID) -> int:
    """Recompute every request whose clock may still run (after working hours, holidays
    or the timezone changed). Stopped results stay frozen. Rows are locked in id order."""
    db.flush()  # the caller's pending calendar rows must be visible (autoflush is off)
    cal = load_calendar(db, organization_id)
    rows = db.scalars(
        _open_requests(organization_id).order_by(ServiceRequest.id).with_for_update()
    ).all()
    for req in rows:
        refresh(db, req, cal=cal)
    return len(rows)


# --- reading ---------------------------------------------------------------------------------


def status_expr(now: datetime) -> ColumnElement[str]:
    """SQL twin of `domain.sla.status_at` over the cache columns (list filter)."""
    return case(
        (ServiceRequest.sla_final_status.is_not(None), ServiceRequest.sla_final_status),
        (
            and_(ServiceRequest.sla_due_at.is_not(None), ServiceRequest.sla_due_at < now),
            literal(SlaStatus.OVERDUE.value),
        ),
        (
            and_(ServiceRequest.sla_at_risk_at.is_not(None), ServiceRequest.sla_at_risk_at <= now),
            literal(SlaStatus.AT_RISK.value),
        ),
        else_=literal(SlaStatus.ON_TRACK.value),
    )


def cached_status(req: ServiceRequest, now: datetime) -> SlaStatus:
    """Python twin of `status_expr` (list items)."""
    if req.sla_final_status is not None:
        return SlaStatus(req.sla_final_status)
    return d.status_at(now, req.sla_due_at, req.sla_at_risk_at)


def escalated_at(db: Session, req: ServiceRequest) -> datetime | None:
    return db.scalar(
        select(SlaEscalation.created_at).where(
            SlaEscalation.organization_id == req.organization_id,
            SlaEscalation.request_id == req.id,
        )
    )


def sla_out(
    db: Session, req: ServiceRequest, *, staff_view: bool, now: datetime | None = None
) -> SlaOut:
    """Exact SLA for the request details (REQ-05), computed from the events."""
    cal = load_calendar(db, req.organization_id)
    events = load_events(db, req)
    state = d.evaluate(cal, events, now or utcnow())
    final = state.stopped_at is not None
    status = (
        SlaStatus(req.sla_final_status)
        if final and req.sla_final_status is not None
        else state.status
    )
    budget = int(state.budget.total_seconds())
    remaining = (
        req.sla_final_remaining_seconds
        if final and req.sla_final_remaining_seconds is not None
        else int(state.remaining.total_seconds())
    )
    return SlaOut(
        status=status,
        final=final,
        priority=state.priority,
        budget_seconds=budget,
        # A frozen result keeps its numbers even if the calendar is edited later.
        used_seconds=budget - remaining,
        remaining_seconds=remaining,
        due_at=state.due_at,
        at_risk_at=state.at_risk_at,
        paused=state.paused_since is not None,
        paused_since=state.paused_since,
        stopped_at=state.stopped_at,
        escalated_at=escalated_at(db, req) if staff_view else None,
        timezone=cal.timezone,
        events=(
            [SlaEventOut(kind=e.kind, at=e.at, priority=e.priority) for e in events]
            if staff_view
            else []
        ),
    )


# --- escalation (SLA-06, SLA-07) ---------------------------------------------------------------


def overdue_requests(organization_id: uuid.UUID, now: datetime):
    """Open requests whose deadline has passed, oldest deadline first."""
    return (
        _open_requests(organization_id)
        .where(ServiceRequest.sla_due_at.is_not(None), ServiceRequest.sla_due_at < now)
        .order_by(ServiceRequest.sla_due_at, ServiceRequest.id)
    )


def overdue_queue(
    db: Session, organization_id: uuid.UUID, page: PageParams, *, now: datetime | None = None
) -> Page[OverdueItem]:
    """SLA-06 queue for dispatchers: open overdue requests of one org, oldest deadline first."""
    total, stmt = count_and_page(db, overdue_requests(organization_id, now or utcnow()), page)
    rows = db.scalars(stmt).all()
    ids = [r.id for r in rows]
    props = {
        p.id: p.name
        for p in db.scalars(select(Property).where(Property.id.in_({r.property_id for r in rows})))
    }
    techs: dict[uuid.UUID, str] = {
        rid: name
        for rid, name in db.execute(
            select(Assignment.request_id, User.full_name)
            .join(TechnicianProfile, TechnicianProfile.id == Assignment.technician_id)
            .join(
                OrganizationMembership,
                OrganizationMembership.id == TechnicianProfile.membership_id,
            )
            .join(User, User.id == OrganizationMembership.user_id)
            .where(Assignment.request_id.in_(ids), Assignment.is_active.is_(True))
        )
    }
    escalations: dict[uuid.UUID, datetime] = {
        rid: at
        for rid, at in db.execute(
            select(SlaEscalation.request_id, SlaEscalation.created_at).where(
                SlaEscalation.organization_id == organization_id,
                SlaEscalation.request_id.in_(ids),
            )
        )
    }
    items = [
        OverdueItem(
            id=r.id,
            title=r.title,
            status=RequestStatus(r.status),
            priority=Priority(r.priority),
            property_name=props.get(r.property_id, ""),
            technician_name=techs.get(r.id),
            due_at=r.sla_due_at,
            paused=r.sla_paused_at is not None,
            escalated_at=escalations.get(r.id),
        )
        for r in rows
        if r.sla_due_at is not None
    ]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


def scan_org(db: Session, organization_id: uuid.UUID, now: datetime) -> ScanResult:
    """Refresh the cache of open requests and escalate the newly overdue ones.

    Exactly once per request: INSERT ... ON CONFLICT DO NOTHING on
    UNIQUE(organization_id, request_id); only the run that inserted the row notifies.
    A concurrent scan waits for the row locks / the unique index and then finds the row.
    Does not commit.
    """
    checked = refresh_open(db, organization_id)
    db.flush()
    overdue: Sequence[ServiceRequest] = db.scalars(overdue_requests(organization_id, now)).all()
    escalated = 0
    for req in overdue:
        assert req.sla_due_at is not None  # noqa: S101 - filtered in SQL
        new_id = db.scalar(
            insert(SlaEscalation)
            .values(
                organization_id=organization_id,
                request_id=req.id,
                due_at=req.sla_due_at,
                priority=req.priority,
            )
            .on_conflict_do_nothing(index_elements=["organization_id", "request_id"])
            .returning(SlaEscalation.id)
        )
        if new_id is None:
            continue  # escalated before (SLA-06: the first overdue moment only)
        escalated += 1
        notifications.sla_escalated(db, req, req.sla_due_at, now=now)
        record_audit(
            db,
            organization_id=organization_id,
            actor_user_id=None,
            action="sla.escalated",
            object_type="service_request",
            object_id=req.id,
            after={
                "escalation_id": new_id,
                "due_at": req.sla_due_at,
                "priority": req.priority,
                "detected_at": now,
            },
        )
    return ScanResult(organizations=1, checked=checked, overdue=len(overdue), escalated=escalated)


def scan(db: Session, now: datetime | None = None) -> ScanResult:
    """`python -m app.cli sla-scan`: every active org, one transaction per org."""
    now = now or utcnow()
    total = ScanResult()
    org_ids = db.scalars(
        select(Organization.id).where(Organization.is_active.is_(True)).order_by(Organization.id)
    ).all()
    for org_id in org_ids:
        result = scan_org(db, org_id, now)
        db.commit()
        total.organizations += 1
        total.checked += result.checked
        total.overdue += result.overdue
        total.escalated += result.escalated
    return total
