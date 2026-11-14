"""Who can see which service request (REQ-06, ROLE-03).

- DISPATCHER / ADMIN: every request of the org.
- CUSTOMER: only requests of their own membership.
- TECHNICIAN: only requests where they hold an active or completed assignment
  (declined / unassigned / canceled visits no longer expose the customer's data).

A request outside this scope is reported as 404, exactly like a missing id.
"""

import uuid
from datetime import datetime

from sqlalchemy import Select, exists, select
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.models import Assignment, ServiceRequest, TechnicianProfile
from app.models.enums import ACTIVE_ASSIGNMENT_STATUSES, AssignmentStatus, Role

TECH_VISIBLE_ASSIGNMENT_STATUSES = tuple(
    s.value for s in (*ACTIVE_ASSIGNMENT_STATUSES, AssignmentStatus.COMPLETED)
)


def technician_profile_id(db: Session, ctx: OrgContext) -> uuid.UUID | None:
    if ctx.role is not Role.TECHNICIAN:
        return None
    return db.scalar(
        select(TechnicianProfile.id).where(
            TechnicianProfile.organization_id == ctx.org_id,
            TechnicianProfile.membership_id == ctx.membership.id,
        )
    )


def visible_requests(db: Session, ctx: OrgContext) -> Select[ServiceRequest]:
    stmt = select(ServiceRequest).where(ServiceRequest.organization_id == ctx.org_id)
    if ctx.role is Role.CUSTOMER:
        return stmt.where(ServiceRequest.customer_membership_id == ctx.membership.id)
    if ctx.role is Role.TECHNICIAN:
        tech_id = technician_profile_id(db, ctx)
        if tech_id is None:
            return stmt.where(ServiceRequest.id.is_(None))  # matches nothing
        return stmt.where(
            exists().where(
                Assignment.organization_id == ctx.org_id,
                Assignment.request_id == ServiceRequest.id,
                Assignment.technician_id == tech_id,
                Assignment.status.in_(TECH_VISIBLE_ASSIGNMENT_STATUSES),
            )
        )
    return stmt


def get_visible_request(
    db: Session, ctx: OrgContext, request_id: uuid.UUID, *, lock: bool = False
) -> ServiceRequest:
    stmt = visible_requests(db, ctx).where(ServiceRequest.id == request_id)
    if lock:
        # Row lock on the request only: concurrent transitions of the same request queue
        # here and each one re-reads the current status after the previous commit.
        stmt = stmt.with_for_update(of=ServiceRequest).execution_options(populate_existing=True)
    req = db.scalar(stmt)
    if req is None:
        raise ApiError(404, "REQUEST_NOT_FOUND", "Service request not found")
    return req


def active_assignment(
    db: Session, request: ServiceRequest, *, lock: bool = False
) -> Assignment | None:
    """The current visit of a request (at most one is active; phase 4 guarantees it)."""
    stmt = (
        select(Assignment)
        .where(
            Assignment.organization_id == request.organization_id,
            Assignment.request_id == request.id,
            Assignment.is_active.is_(True),
        )
        .order_by(Assignment.created_at.desc())
        .limit(1)
    )
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def last_completed_assignment(db: Session, request: ServiceRequest) -> Assignment | None:
    """The most recent finished visit (shown on COMPLETED / CLOSED requests, which have no
    active assignment any more)."""
    return db.scalar(
        select(Assignment)
        .where(
            Assignment.organization_id == request.organization_id,
            Assignment.request_id == request.id,
            Assignment.status == AssignmentStatus.COMPLETED.value,
        )
        .order_by(Assignment.end_at.desc(), Assignment.created_at.desc())
        .limit(1)
    )


# Phase 14: a customer can answer a visit only before it starts: the request is waiting
# for the visit and the assignment has not been started.
ANSWERABLE_REQUEST_STATUSES = ("SCHEDULED", "ACCEPTED")
ANSWERABLE_ASSIGNMENT_STATUSES = (AssignmentStatus.SCHEDULED.value, AssignmentStatus.ACCEPTED.value)


def visit_answer_denial(
    request: ServiceRequest, assignment: Assignment | None, now: datetime
) -> ApiError | None:
    """Why the customer cannot answer this visit now, or None. Shared by the
    `visit-response` command and `allowed_actions`, so the button and the server agree."""
    if (
        assignment is None
        or request.status not in ANSWERABLE_REQUEST_STATUSES
        or assignment.status not in ANSWERABLE_ASSIGNMENT_STATUSES
    ):
        return ApiError(
            409,
            "VISIT_CHANGED",
            "This visit was moved or removed. Reload the request to see the current one.",
            {"status": request.status},
        )
    if assignment.start_at <= now:
        return ApiError(
            409,
            "VISIT_ALREADY_STARTED",
            "The visit time has already come; contact the dispatcher instead",
            {"start_at": assignment.start_at.isoformat()},
        )
    return None
