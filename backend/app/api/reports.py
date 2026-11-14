"""Reports and dashboard (REPORT-01..05) and the audit feed (ORG-05).

Reports: DISPATCHER and ADMIN. Audit feed: ADMIN only. Everything is limited to the
organization of `X-Org-Id`.
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import AdminCtx, DbSession, StaffCtx
from app.schemas import reports as s
from app.schemas.audit import AuditEventOut, AuditFacetsOut
from app.schemas.common import Page, PageParams, page_params
from app.services import audit_feed, reports

router = APIRouter(tags=["reports"])
Paging = Annotated[PageParams, Depends(page_params)]


def report_filters(
    date_from: Annotated[
        date | None, Query(description="First org-local day (default: 13 days before date_to)")
    ] = None,
    date_to: Annotated[
        date | None, Query(description="Last org-local day (default: today)")
    ] = None,
    category_id: uuid.UUID | None = None,
    property_id: Annotated[uuid.UUID | None, Query(description="Serviced site (object)")] = None,
    technician_id: uuid.UUID | None = None,
) -> reports.Filters:
    return reports.Filters(
        date_from=date_from,
        date_to=date_to,
        category_id=category_id,
        property_id=property_id,
        technician_id=technician_id,
    )


ReportFilters = Annotated[reports.Filters, Depends(report_filters)]


@router.get("/reports/dashboard", response_model=s.Dashboard)
def dashboard(ctx: StaffCtx, db: DbSession, f: ReportFilters) -> s.Dashboard:
    """Requests by status, open, overdue, completions in the period, the next visits and
    technician utilization (REPORT-01). At most 366 days per period."""
    return reports.dashboard(db, ctx, f)


@router.get("/reports/daily", response_model=s.DailyReport)
def daily(ctx: StaffCtx, db: DbSession, f: ReportFilters) -> s.DailyReport:
    """New vs completed requests per org-local day, plus new requests by priority and by
    category (REPORT-02). Default period: the last 14 days."""
    return reports.daily(db, ctx, f)


@router.get("/reports/utilization", response_model=s.UtilizationReport)
def utilization(
    ctx: StaffCtx, db: DbSession, f: ReportFilters, page: Paging
) -> s.UtilizationReport:
    """Scheduled / available minutes per active technician (REPORT-03), not capped at
    100%; see `methodology` in the response. Rows are paginated, totals cover all."""
    return reports.utilization(db, ctx, f, page)


@router.get("/reports/costs", response_model=s.CostsReport)
def costs(ctx: StaffCtx, db: DbSession, f: ReportFilters) -> s.CostsReport:
    """Approved estimate totals and used material cost in the period, integer tyiyn
    (REPORT-04). Approved estimates are not received payments."""
    return reports.costs(db, ctx, f)


@router.get("/audit-events/facets", response_model=AuditFacetsOut)
def audit_facets(ctx: AdminCtx, db: DbSession) -> AuditFacetsOut:
    """Distinct actions and object types of this organization's feed (for filters). Admins only."""
    return audit_feed.facets(db, ctx)


@router.get("/audit-events", response_model=Page[AuditEventOut])
def audit_events(
    ctx: AdminCtx,
    db: DbSession,
    page: Paging,
    actor_user_id: uuid.UUID | None = None,
    action: Annotated[str | None, Query(max_length=64, description="Exact action")] = None,
    object_type: Annotated[str | None, Query(max_length=64)] = None,
    object_id: Annotated[str | None, Query(max_length=64)] = None,
    date_from: Annotated[date | None, Query(description="Org-local day, inclusive")] = None,
    date_to: Annotated[date | None, Query(description="Org-local day, inclusive")] = None,
) -> Page[AuditEventOut]:
    """Immutable audit feed of this organization, newest first (ORG-05). Admins only."""
    return audit_feed.list_events(
        db,
        ctx,
        audit_feed.AuditFilters(
            actor_user_id=actor_user_id,
            action=action,
            object_type=object_type,
            object_id=object_id,
            date_from=date_from,
            date_to=date_to,
        ),
        page,
    )
