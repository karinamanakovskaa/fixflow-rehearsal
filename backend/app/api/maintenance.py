"""Preventive maintenance plans (PM-01..05). DISPATCHER and ADMIN only."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import DbSession, IdempotencyKeyHeader, StaffCtx
from app.schemas import maintenance as s
from app.schemas.common import Page, PageParams, page_params
from app.services import maintenance as svc

router = APIRouter(prefix="/maintenance-plans", tags=["maintenance"])
Paging = Annotated[PageParams, Depends(page_params)]


@router.get("", response_model=Page[s.PlanOut])
def list_plans(
    ctx: StaffCtx,
    db: DbSession,
    page: Paging,
    asset_id: uuid.UUID | None = None,
    is_active: bool | None = None,
) -> Page[s.PlanOut]:
    """Plans of this organization with their next occurrence, sorted by title."""
    return svc.list_plans(db, ctx, page, asset_id=asset_id, is_active=is_active)


@router.post("", response_model=s.PlanOut, status_code=201)
def create_plan(body: s.PlanIn, ctx: StaffCtx, db: DbSession) -> s.PlanOut:
    """New WEEKLY/MONTHLY plan for an ACTIVE asset (409 ASSET_RETIRED / ASSET_NOT_ACTIVE)."""
    return svc.create_plan(db, ctx, body)


@router.post("/generate", response_model=s.GenerateResult)
def generate(
    body: s.GenerateIn, ctx: StaffCtx, db: DbSession, key: IdempotencyKeyHeader
) -> s.GenerateResult:
    """Create requests for every due occurrence up to `as_of` (this organization only).

    Safe to repeat: an occurrence never gets a second request (database UNIQUE
    constraint). Same as `python -m app.cli pm-generate`. Optional `Idempotency-Key`."""
    return svc.generate_in_org(db, ctx, body, key)


@router.get("/{plan_id}", response_model=s.PlanOut)
def get_plan(plan_id: uuid.UUID, ctx: StaffCtx, db: DbSession) -> s.PlanOut:
    return svc.get_plan(db, ctx, plan_id)


@router.patch("/{plan_id}", response_model=s.PlanOut)
def patch_plan(plan_id: uuid.UUID, body: s.PlanPatch, ctx: StaffCtx, db: DbSession) -> s.PlanOut:
    """Edit title/description/priority or disable (`is_active: false`) the plan.
    Disabling stops future generation; requests generated earlier stay (PM-04)."""
    return svc.update_plan(db, ctx, plan_id, body)


@router.get("/{plan_id}/requests", response_model=Page[s.PlanRequestItem])
def plan_requests(
    plan_id: uuid.UUID, ctx: StaffCtx, db: DbSession, page: Paging
) -> Page[s.PlanRequestItem]:
    """Requests generated from the plan, newest occurrence first (PM-05 history)."""
    return svc.list_plan_requests(db, ctx, plan_id, page)
