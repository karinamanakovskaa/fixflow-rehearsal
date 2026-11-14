"""Estimates (EST-01..06): versions by staff, decisions by the customer."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import CustomerCtx, DbSession, IdempotencyKeyHeader, OrgCtx, StaffCtx
from app.schemas import estimates as s
from app.schemas.common import Page, PageParams, page_params
from app.services import estimates as svc

router = APIRouter(tags=["estimates"])
Paging = Annotated[PageParams, Depends(page_params)]


@router.get("/requests/{request_id}/estimates", response_model=Page[s.EstimateOut])
def list_estimates(
    request_id: uuid.UUID, ctx: OrgCtx, db: DbSession, page: Paging
) -> Page[s.EstimateOut]:
    """All versions, newest first. Customers and technicians do not see drafts."""
    return svc.list_estimates(db, ctx, request_id, page)


@router.post("/requests/{request_id}/estimates", response_model=s.EstimateOut, status_code=201)
def create_estimate(
    request_id: uuid.UUID, body: s.EstimateIn, ctx: StaffCtx, db: DbSession
) -> s.EstimateOut:
    """New DRAFT version. A second draft -> 409 DRAFT_EXISTS."""
    return svc.create_estimate(db, ctx, request_id, body)


@router.get("/estimates/{estimate_id}", response_model=s.EstimateOut)
def get_estimate(estimate_id: uuid.UUID, ctx: OrgCtx, db: DbSession) -> s.EstimateOut:
    return svc.get_estimate(db, ctx, estimate_id)


@router.put("/estimates/{estimate_id}", response_model=s.EstimateOut)
def update_estimate(
    estimate_id: uuid.UUID, body: s.EstimateIn, ctx: StaffCtx, db: DbSession
) -> s.EstimateOut:
    """Replace the content of a DRAFT. Submitted -> 409 ESTIMATE_IMMUTABLE."""
    return svc.update_draft(db, ctx, estimate_id, body)


@router.post("/estimates/{estimate_id}/submit", response_model=s.EstimateOut)
def submit_estimate(estimate_id: uuid.UUID, ctx: StaffCtx, db: DbSession) -> s.EstimateOut:
    """DRAFT -> AWAITING_APPROVAL; the previous current version becomes SUPERSEDED."""
    return svc.submit(db, ctx, estimate_id)


@router.post("/estimates/{estimate_id}/withdraw", response_model=s.EstimateOut)
def withdraw_estimate(
    estimate_id: uuid.UUID, body: s.WithdrawIn, ctx: StaffCtx, db: DbSession
) -> s.EstimateOut:
    """DRAFT / AWAITING_APPROVAL / REJECTED -> SUPERSEDED without a replacement."""
    return svc.withdraw(db, ctx, estimate_id, body)


@router.post("/estimates/{estimate_id}/approve", response_model=s.EstimateOut)
def approve_estimate(
    estimate_id: uuid.UUID, ctx: CustomerCtx, db: DbSession, key: IdempotencyKeyHeader
) -> s.EstimateOut:
    """The customer approves their waiting estimate. Already decided -> 409."""
    return svc.decide(db, ctx, estimate_id, approve=True, reason=None, idempotency_key=key)


@router.post("/estimates/{estimate_id}/reject", response_model=s.EstimateOut)
def reject_estimate(
    estimate_id: uuid.UUID,
    body: s.RejectIn,
    ctx: CustomerCtx,
    db: DbSession,
    key: IdempotencyKeyHeader,
) -> s.EstimateOut:
    """The customer rejects their waiting estimate; a reason is required."""
    return svc.decide(db, ctx, estimate_id, approve=False, reason=body.reason, idempotency_key=key)
