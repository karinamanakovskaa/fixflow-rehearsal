"""Reports and dashboard (REPORT-01..05). Staff only (routers); every query is filtered
by the caller's organization, so ids of another org simply match nothing.

Period: org-local days `date_from`..`date_to` inclusive (default: the last 14 days up to
today), converted to the UTC range [local midnight of date_from, local midnight after
date_to). Filters: category, property ("object"), technician.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, exists, func, select
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.domain import utilization as u
from app.domain.availability import local_day_bounds_utc, minutes_of
from app.domain.money import format_kgs
from app.models import (
    Assignment,
    Estimate,
    MaterialUsage,
    OrganizationMembership,
    ServiceCategory,
    ServiceRequest,
    TechnicianAvailability,
    TechnicianProfile,
    TechnicianTimeOff,
    User,
)
from app.models.enums import AssignmentStatus, EstimateStatus, Priority, RequestStatus
from app.schemas import reports as s
from app.schemas.common import PageParams
from app.services.common import utcnow
from app.services.request_access import TECH_VISIBLE_ASSIGNMENT_STATUSES
from app.services.sla import CLOSED_STATUSES

DEFAULT_DAYS = 14
MAX_DAYS = 366
UPCOMING_VISITS = 10
# Visits that count as scheduled work: active ones and completed ones.
COUNTED_ASSIGNMENT_STATUSES = TECH_VISIBLE_ASSIGNMENT_STATUSES

METHODOLOGY = (
    "utilization = scheduled minutes / available minutes. Scheduled: the part inside the "
    "period of visits with status SCHEDULED, ACCEPTED, IN_PROGRESS, BLOCKED or COMPLETED "
    "(category/property filters apply to visits). Available: weekly availability of each "
    "active technician on every local day of the period minus time off; org holidays are "
    "not subtracted. Inactive technicians are excluded from both sums. Not capped at "
    "100%: above 100% means visits stand where the technician is no longer available."
)


@dataclass(frozen=True)
class Filters:
    date_from: date | None = None
    date_to: date | None = None
    category_id: uuid.UUID | None = None
    property_id: uuid.UUID | None = None
    technician_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Period:
    first_day: date
    last_day: date
    tz: str
    start: datetime
    end: datetime

    def out(self) -> s.ReportPeriod:
        return s.ReportPeriod(
            date_from=self.first_day,
            date_to=self.last_day,
            days=(self.last_day - self.first_day).days + 1,
            timezone=self.tz,
            start_at=self.start,
            end_at=self.end,
        )


def resolve_period(ctx: OrgContext, f: Filters) -> Period:
    tz = ctx.org.timezone
    last = f.date_to or utcnow().astimezone(ZoneInfo(tz)).date()
    first = f.date_from or last - timedelta(days=DEFAULT_DAYS - 1)
    if first > last:
        raise ApiError(422, "INVALID_PERIOD", "date_from must not be after date_to")
    days = (last - first).days + 1
    if days > MAX_DAYS:
        raise ApiError(
            422, "PERIOD_TOO_LONG", f"A report covers at most {MAX_DAYS} days", {"days": days}
        )
    start, end = local_day_bounds_utc(first, days, tz)
    return Period(first_day=first, last_day=last, tz=tz, start=start, end=end)


def _request_conditions(
    ctx: OrgContext, f: Filters, *, technician: bool = True
) -> list[ColumnElement[bool]]:
    conds: list[ColumnElement[bool]] = [ServiceRequest.organization_id == ctx.org_id]
    if f.category_id is not None:
        conds.append(ServiceRequest.category_id == f.category_id)
    if f.property_id is not None:
        conds.append(ServiceRequest.property_id == f.property_id)
    if technician and f.technician_id is not None:
        # Requests this technician works or worked on (not declined/unassigned visits).
        conds.append(
            exists().where(
                Assignment.organization_id == ctx.org_id,
                Assignment.request_id == ServiceRequest.id,
                Assignment.technician_id == f.technician_id,
                Assignment.status.in_(COUNTED_ASSIGNMENT_STATUSES),
            )
        )
    return conds


def _in_period(column: Any, p: Period) -> ColumnElement[bool]:
    """`column` in [period start, period end) - a timestamptz column."""
    return and_(column >= p.start, column < p.end)


def _count(db: Session, *conds: ColumnElement[bool]) -> int:
    return db.scalar(select(func.count()).select_from(ServiceRequest).where(*conds)) or 0


# --- REPORT-03: utilization ----------------------------------------------------------------


def _technician_rows(
    db: Session, ctx: OrgContext, f: Filters, p: Period
) -> list[s.TechnicianUtilization]:
    techs = db.execute(
        select(TechnicianProfile.id, User.full_name)
        .join(OrganizationMembership, OrganizationMembership.id == TechnicianProfile.membership_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            TechnicianProfile.organization_id == ctx.org_id,
            TechnicianProfile.is_active.is_(True),
            OrganizationMembership.is_active.is_(True),
            User.is_active.is_(True),
            *([TechnicianProfile.id == f.technician_id] if f.technician_id else []),
        )
        .order_by(User.full_name, TechnicianProfile.id)
    ).all()
    ids = [tech_id for tech_id, _ in techs]
    if not ids:
        return []

    weekly: dict[uuid.UUID, list[tuple[int, int, int]]] = {i: [] for i in ids}
    for tech_id, weekday, start, end in db.execute(
        select(
            TechnicianAvailability.technician_id,
            TechnicianAvailability.weekday,
            TechnicianAvailability.start_time,
            TechnicianAvailability.end_time,
        ).where(
            TechnicianAvailability.organization_id == ctx.org_id,
            TechnicianAvailability.technician_id.in_(ids),
        )
    ):
        weekly[tech_id].append((weekday, minutes_of(start), minutes_of(end)))

    time_off: dict[uuid.UUID, list[u.Interval]] = {i: [] for i in ids}
    for tech_id, start_at, end_at in db.execute(
        select(
            TechnicianTimeOff.technician_id, TechnicianTimeOff.start_at, TechnicianTimeOff.end_at
        ).where(
            TechnicianTimeOff.organization_id == ctx.org_id,
            TechnicianTimeOff.technician_id.in_(ids),
            TechnicianTimeOff.start_at < p.end,
            TechnicianTimeOff.end_at > p.start,
        )
    ):
        time_off[tech_id].append((start_at, end_at))

    visits: dict[uuid.UUID, list[u.Interval]] = {i: [] for i in ids}
    for tech_id, start_at, end_at in db.execute(
        select(Assignment.technician_id, Assignment.start_at, Assignment.end_at)
        .join(
            ServiceRequest,
            and_(
                ServiceRequest.id == Assignment.request_id,
                ServiceRequest.organization_id == Assignment.organization_id,
            ),
        )
        .where(
            Assignment.organization_id == ctx.org_id,
            Assignment.technician_id.in_(ids),
            Assignment.status.in_(COUNTED_ASSIGNMENT_STATUSES),
            Assignment.start_at < p.end,
            Assignment.end_at > p.start,
            *_request_conditions(ctx, f, technician=False),
        )
    ):
        visits[tech_id].append((start_at, end_at))

    rows = []
    for tech_id, name in techs:
        scheduled = u.scheduled_minutes(visits[tech_id], p.start, p.end)
        available = u.available_minutes(
            weekly[tech_id], time_off[tech_id], p.first_day, p.last_day, p.tz
        )
        rows.append(
            s.TechnicianUtilization(
                technician_id=tech_id,
                name=name,
                scheduled_minutes=scheduled,
                available_minutes=available,
                utilization_pct=u.utilization_pct(scheduled, available),
                overloaded=scheduled > available,
            )
        )
    return rows


def _totals(rows: list[s.TechnicianUtilization]) -> s.UtilizationTotals:
    scheduled = sum(r.scheduled_minutes for r in rows)
    available = sum(r.available_minutes for r in rows)
    return s.UtilizationTotals(
        technicians=len(rows),
        scheduled_minutes=scheduled,
        available_minutes=available,
        utilization_pct=u.utilization_pct(scheduled, available),
        overloaded=scheduled > available,
    )


def utilization(db: Session, ctx: OrgContext, f: Filters, page: PageParams) -> s.UtilizationReport:
    p = resolve_period(ctx, f)
    rows = _technician_rows(db, ctx, f, p)
    return s.UtilizationReport(
        period=p.out(),
        methodology=METHODOLOGY,
        totals=_totals(rows),
        items=rows[page.offset : page.offset + page.limit],
        total=len(rows),
        limit=page.limit,
        offset=page.offset,
    )


# --- REPORT-01: dashboard ------------------------------------------------------------------


def _upcoming_visits(db: Session, ctx: OrgContext, f: Filters) -> list[s.UpcomingVisit]:
    stmt = (
        select(Assignment, ServiceRequest.title, User.full_name)
        .join(
            ServiceRequest,
            and_(
                ServiceRequest.id == Assignment.request_id,
                ServiceRequest.organization_id == Assignment.organization_id,
            ),
        )
        .join(TechnicianProfile, TechnicianProfile.id == Assignment.technician_id)
        .join(OrganizationMembership, OrganizationMembership.id == TechnicianProfile.membership_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            Assignment.organization_id == ctx.org_id,
            Assignment.is_active.is_(True),
            Assignment.start_at >= utcnow(),
            *_request_conditions(ctx, f, technician=False),
        )
        .order_by(Assignment.start_at, Assignment.id)
        .limit(UPCOMING_VISITS)
    )
    if f.technician_id is not None:
        stmt = stmt.where(Assignment.technician_id == f.technician_id)
    return [
        s.UpcomingVisit(
            assignment_id=a.id,
            request_id=a.request_id,
            request_title=title,
            technician_id=a.technician_id,
            technician_name=name,
            start_at=a.start_at,
            end_at=a.end_at,
            status=AssignmentStatus(a.status),
        )
        for a, title, name in db.execute(stmt).all()
    ]


def dashboard(db: Session, ctx: OrgContext, f: Filters) -> s.Dashboard:
    p = resolve_period(ctx, f)
    conds = _request_conditions(ctx, f)
    counts = dict(
        db.execute(
            select(ServiceRequest.status, func.count())
            .where(*conds)
            .group_by(ServiceRequest.status)
        ).all()
    )
    closed = {st.value for st in CLOSED_STATUSES}
    open_conds = [*conds, ServiceRequest.status.not_in(closed)]
    return s.Dashboard(
        period=p.out(),
        by_status=[s.StatusCount(status=st, count=counts.get(st.value, 0)) for st in RequestStatus],
        open_count=sum(n for st, n in counts.items() if st not in closed),
        overdue_count=_count(
            db,
            *open_conds,
            ServiceRequest.sla_due_at.is_not(None),
            ServiceRequest.sla_due_at < utcnow(),
        ),
        completed_in_period=_count(db, *conds, _in_period(ServiceRequest.completed_at, p)),
        upcoming_visits=_upcoming_visits(db, ctx, f),
        utilization=_totals(_technician_rows(db, ctx, f, p)),
    )


# --- REPORT-02: daily chart and distribution --------------------------------------------------


def _per_local_day(
    db: Session, column: Any, conds: list[ColumnElement[bool]], p: Period
) -> dict[date, int]:
    local_day = func.date(func.timezone(p.tz, column))  # org-local calendar day
    return {
        day: n
        for day, n in db.execute(
            select(local_day, func.count())
            .select_from(ServiceRequest)
            .where(*conds, _in_period(column, p))
            .group_by(local_day)
        ).all()
    }


def daily(db: Session, ctx: OrgContext, f: Filters) -> s.DailyReport:
    p = resolve_period(ctx, f)
    conds = _request_conditions(ctx, f)
    created = _per_local_day(db, ServiceRequest.created_at, conds, p)
    completed = _per_local_day(db, ServiceRequest.completed_at, conds, p)
    days = []
    day = p.first_day
    while day <= p.last_day:
        days.append(
            s.DailyPoint(date=day, created=created.get(day, 0), completed=completed.get(day, 0))
        )
        day += timedelta(days=1)

    created_conds = [*conds, _in_period(ServiceRequest.created_at, p)]
    by_priority = dict(
        db.execute(
            select(ServiceRequest.priority, func.count())
            .where(*created_conds)
            .group_by(ServiceRequest.priority)
        ).all()
    )
    by_category = db.execute(
        select(ServiceCategory.id, ServiceCategory.name, func.count())
        .join(
            ServiceRequest,
            and_(
                ServiceRequest.category_id == ServiceCategory.id,
                ServiceRequest.organization_id == ServiceCategory.organization_id,
            ),
        )
        .where(*created_conds)
        .group_by(ServiceCategory.id, ServiceCategory.name)
        .order_by(func.count().desc(), ServiceCategory.name)
    ).all()
    return s.DailyReport(
        period=p.out(),
        days=days,
        by_priority=[
            s.PriorityCount(priority=pr, count=by_priority.get(pr.value, 0))
            for pr in (Priority.HIGH, Priority.NORMAL, Priority.LOW)
        ],
        by_category=[
            s.CategoryCount(category_id=cid, category_name=name, count=n)
            for cid, name, n in by_category
        ],
    )


# --- REPORT-04: estimates and materials ------------------------------------------------------


def costs(db: Session, ctx: OrgContext, f: Filters) -> s.CostsReport:
    p = resolve_period(ctx, f)
    req_join = and_(
        ServiceRequest.id == Estimate.request_id,
        ServiceRequest.organization_id == Estimate.organization_id,
    )
    est_count, est_sum = db.execute(
        select(func.count(), func.coalesce(func.sum(Estimate.total_tyiyn), 0))
        .select_from(Estimate)
        .join(ServiceRequest, req_join)
        .where(
            Estimate.organization_id == ctx.org_id,
            Estimate.status == EstimateStatus.APPROVED.value,
            _in_period(Estimate.decided_at, p),
            *_request_conditions(ctx, f),
        )
    ).one()

    mat_stmt = (
        select(func.count(), func.coalesce(func.sum(MaterialUsage.total_tyiyn), 0))
        .select_from(MaterialUsage)
        .join(
            ServiceRequest,
            and_(
                ServiceRequest.id == MaterialUsage.request_id,
                ServiceRequest.organization_id == MaterialUsage.organization_id,
            ),
        )
        .where(
            MaterialUsage.organization_id == ctx.org_id,
            _in_period(MaterialUsage.created_at, p),
            *_request_conditions(ctx, f, technician=False),
        )
    )
    if f.technician_id is not None:
        mat_stmt = mat_stmt.where(MaterialUsage.technician_id == f.technician_id)
    mat_count, mat_sum = db.execute(mat_stmt).one()
    # PostgreSQL SUM(bigint) is NUMERIC -> Decimal; int() is exact (no floats).
    return s.CostsReport(
        period=p.out(),
        approved_estimates_count=est_count,
        approved_estimates_total_tyiyn=int(est_sum),
        approved_estimates_total_display=format_kgs(int(est_sum)),
        materials_used_count=mat_count,
        materials_used_total_tyiyn=int(mat_sum),
        materials_used_total_display=format_kgs(int(mat_sum)),
    )
