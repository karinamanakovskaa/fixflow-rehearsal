"""Service requests (REQ-01..06), lifecycle transitions (LIFE-01..09), timeline (COMM-07)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import CustomerCtx, DbSession, OrgCtx, StaffCtx
from app.models.enums import Priority, RequestStatus, SlaStatus
from app.schemas import requests as s
from app.schemas.common import Page, PageParams, page_params
from app.services import feedback, lifecycle, notes, visit_response
from app.services import requests as svc

router = APIRouter(tags=["requests"])
Paging = Annotated[PageParams, Depends(page_params)]


@router.get("/categories", response_model=Page[s.CategoryPublic])
def list_categories(ctx: OrgCtx, db: DbSession, page: Paging) -> Page[s.CategoryPublic]:
    """Active service categories, for any member (e.g. the new-request form)."""
    return svc.list_active_categories(db, ctx, page)


@router.post("/requests", response_model=s.RequestDetail, status_code=201)
def create_request(body: s.RequestCreate, ctx: CustomerCtx, db: DbSession) -> s.RequestDetail:
    """Customer creates a request on one of their own properties (REQ-01, ASSET-03)."""
    req = svc.create_request(db, ctx, body)
    return svc.request_detail(db, ctx, req)


@router.get("/requests", response_model=Page[s.RequestListItem])
def list_requests(
    ctx: OrgCtx,
    db: DbSession,
    page: Paging,
    q: Annotated[
        str | None,
        Query(max_length=100, description="Request id or its prefix, title, address"),
    ] = None,
    status: Annotated[list[RequestStatus] | None, Query()] = None,
    priority: Priority | None = None,
    category_id: uuid.UUID | None = None,
    property_id: uuid.UUID | None = None,
    asset_id: uuid.UUID | None = None,
    technician_id: uuid.UUID | None = None,
    sla_status: Annotated[
        list[SlaStatus] | None, Query(description="SLA state now (SLA-04), repeatable")
    ] = None,
    visit_response: Annotated[
        s.VisitResponseFilter | None,
        Query(
            description="The customer's answer to the active visit: CONFIRMED, "
            "CANNOT_ATTEND (asks to reschedule) or NONE (not answered yet)"
        ),
    ] = None,
    sort: s.RequestSort = "-created_at",
) -> Page[s.RequestListItem]:
    """Staff: all org requests; customer: own; technician: assigned (REQ-04, REQ-06).

    `sort=sla_due_at` lists the nearest deadline first; paused clocks come last."""
    return svc.list_requests(
        db,
        ctx,
        page,
        q=q,
        statuses=status,
        priority=priority,
        category_id=category_id,
        property_id=property_id,
        asset_id=asset_id,
        technician_id=technician_id,
        sla_statuses=sla_status,
        visit_response=visit_response,
        sort=sort,
    )


@router.get("/requests/{request_id}", response_model=s.RequestDetail)
def get_request(request_id: uuid.UUID, ctx: OrgCtx, db: DbSession) -> s.RequestDetail:
    """Details with `allowed_actions` for the current user and the timeline (REQ-05)."""
    return svc.get_request_detail(db, ctx, request_id)


@router.post("/requests/{request_id}/transitions", response_model=s.RequestDetail)
def transition_request(
    request_id: uuid.UUID, body: s.TransitionIn, ctx: OrgCtx, db: DbSession
) -> s.RequestDetail:
    """Change the status. Illegal move -> 409 ILLEGAL_TRANSITION; role -> 403;
    missing reason/note -> 422; not the assigned technician -> 403."""
    req = lifecycle.transition(db, ctx, request_id, body)
    return svc.request_detail(db, ctx, req)


@router.post("/requests/{request_id}/visit-response", response_model=s.RequestDetail)
def respond_to_visit(
    request_id: uuid.UUID, body: s.VisitResponseIn, ctx: CustomerCtx, db: DbSession
) -> s.RequestDetail:
    """The customer confirms the planned visit or asks for another time (phase 14).

    CANNOT_ATTEND needs a new window (it replaces the request's preferred window).
    Staff and technicians -> 403; another customer's or org's request -> 404; the visit was
    moved/removed (`assignment_id` is not the active one) -> 409 VISIT_CHANGED; the visit
    has started -> 409 VISIT_ALREADY_STARTED. Same `client_command_id` + same body -> the
    original result; other body -> 409 IDEMPOTENCY_KEY_REUSED."""
    return visit_response.respond(db, ctx, request_id, body)


@router.post("/requests/{request_id}/feedback", response_model=s.RequestDetail, status_code=201)
def rate_request(
    request_id: uuid.UUID, body: s.FeedbackIn, ctx: CustomerCtx, db: DbSession
) -> s.RequestDetail:
    """Rate an own CLOSED request once (1-5, optional comment). Not closed -> 409
    REQUEST_NOT_CLOSED; already rated -> 409 FEEDBACK_EXISTS. The rating can also be sent
    with the close itself (`feedback` in the transition body)."""
    req = feedback.rate(db, ctx, request_id, body)
    return svc.request_detail(db, ctx, req)


@router.patch("/requests/{request_id}/triage", response_model=s.RequestDetail)
def triage_request(
    request_id: uuid.UUID, body: s.TriageIn, ctx: StaffCtx, db: DbSession
) -> s.RequestDetail:
    """Change category and/or priority with a reason (REQ-03)."""
    req = svc.triage(db, ctx, request_id, body)
    return svc.request_detail(db, ctx, req)


@router.post("/requests/{request_id}/duplicate", response_model=s.RequestDetail)
def mark_duplicate(
    request_id: uuid.UUID, body: s.DuplicateIn, ctx: StaffCtx, db: DbSession
) -> s.RequestDetail:
    """Link this request to the original one it duplicates (REQ-03)."""
    req = svc.mark_duplicate(db, ctx, request_id, body)
    return svc.request_detail(db, ctx, req)


@router.post("/requests/{request_id}/triage-notes", response_model=s.NoteOut, status_code=201)
def add_triage_note(
    request_id: uuid.UUID, body: s.TriageNoteIn, ctx: StaffCtx, db: DbSession
) -> s.NoteOut:
    """Internal triage note; a retry with the same `client_command_id` is safe."""
    return svc.add_triage_note(db, ctx, request_id, body)


@router.post("/requests/{request_id}/notes", response_model=s.NoteOut, status_code=201)
def add_note(request_id: uuid.UUID, body: s.NoteIn, ctx: OrgCtx, db: DbSession) -> s.NoteOut:
    """Immutable note (COMM-01/02). Customers: PUBLIC only. `client_command_id` is
    required: a retry with the same id returns the original note (API-03/04)."""
    return notes.add_note(
        db,
        ctx,
        request_id,
        body=body.body,
        visibility=body.visibility,
        client_command_id=body.client_command_id,
        attachment_ids=body.attachment_ids,
    )


@router.get("/requests/{request_id}/notes", response_model=Page[s.NoteOut])
def list_notes(request_id: uuid.UUID, ctx: OrgCtx, db: DbSession, page: Paging) -> Page[s.NoteOut]:
    """Notes oldest first. Customers never receive INTERNAL notes."""
    return notes.list_notes(db, ctx, request_id, page)
