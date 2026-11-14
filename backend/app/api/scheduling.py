"""Assignments, candidates and technician schedules (SCHED-01..07, LIFE-02/03).

Unassign (dispatcher) and decline (technician) are transitions to TRIAGED:
`POST /requests/{id}/transitions {"to_status": "TRIAGED"}`.
"""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime

from app.api.deps import DbSession, IdempotencyKeyHeader, ScheduleCtx, StaffCtx
from app.schemas import scheduling as s
from app.schemas.common import Page, PageParams, page_params
from app.schemas.requests import RequestDetail
from app.services import scheduling as svc

router = APIRouter(tags=["scheduling"])
Paging = Annotated[PageParams, Depends(page_params)]


@router.get("/requests/{request_id}/candidates", response_model=Page[s.CandidateOut])
def list_candidates(
    request_id: uuid.UUID,
    ctx: StaffCtx,
    db: DbSession,
    page: Paging,
    start_at: AwareDatetime | None = None,
    end_at: AwareDatetime | None = None,
    eligible_only: bool = False,
) -> Page[s.CandidateOut]:
    """Technicians with skills, availability, load and rejection reasons (SCHED-05).
    Without `start_at`/`end_at` only skills and activity are checked."""
    return svc.candidates(
        db,
        ctx,
        request_id,
        page,
        start_at=start_at,
        end_at=end_at,
        eligible_only=eligible_only,
    )


@router.get("/requests/{request_id}/slot-suggestions", response_model=s.SlotSuggestionsOut)
def slot_suggestions(
    request_id: uuid.UUID,
    ctx: StaffCtx,
    db: DbSession,
    reschedule: Annotated[
        bool,
        Query(
            description="Suggest a new time for the planned visit instead (SCHEDULED/ACCEPTED "
            "request; otherwise 409 NOTHING_TO_RESCHEDULE). Book it with "
            "`/assignment/reschedule`."
        ),
    ] = False,
) -> s.SlotSuggestionsOut:
    """Smart Slot Finder: the 3 best visit times in the next 7 days for a request that can
    be assigned now (otherwise 409 like the assignment). Every suggestion passes the same
    checks as `POST /requests/{id}/assignment`; book one with that endpoint.
    Slots inside the customer's preferred window rank first (it is updated when the
    customer answers "can't make it" to a planned visit)."""
    return svc.suggest_slots(db, ctx, request_id, reschedule=reschedule)


@router.post("/requests/{request_id}/assignment", response_model=RequestDetail, status_code=201)
def assign(
    request_id: uuid.UUID,
    body: s.AssignIn,
    ctx: StaffCtx,
    db: DbSession,
    key: IdempotencyKeyHeader,
) -> RequestDetail:
    """Assign a technician: TRIAGED -> SCHEDULED. Refused slot -> 422 (bad time) or
    409 (`ASSIGNMENT_REJECTED` with reasons, `ASSIGNMENT_CONFLICT` on overlap).
    Idempotent with the optional `Idempotency-Key` header."""
    return svc.assign(db, ctx, request_id, body, key)


@router.post("/requests/{request_id}/assignment/reschedule", response_model=RequestDetail)
def reschedule(
    request_id: uuid.UUID,
    body: s.RescheduleIn,
    ctx: StaffCtx,
    db: DbSession,
    key: IdempotencyKeyHeader,
) -> RequestDetail:
    """Move a visit that has not started to another time and/or technician.
    `reason` is required. Idempotent with the optional `Idempotency-Key` header."""
    return svc.reschedule(db, ctx, request_id, body, key)


@router.get("/schedule", response_model=s.ScheduleOut)
def get_schedule(
    ctx: ScheduleCtx,
    db: DbSession,
    day: Annotated[date, Query(alias="date", description="Local date in the org timezone")],
    view: Literal["day", "week"] = "day",
    technician_id: uuid.UUID | None = None,
    include_ended: bool = False,
) -> s.ScheduleOut:
    """Day or week timeline per technician (SCHED-07). A technician sees only themselves."""
    return svc.schedule(db, ctx, day, view, technician_id, include_ended=include_ended)
