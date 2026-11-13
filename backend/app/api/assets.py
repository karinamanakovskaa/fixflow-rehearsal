"""Assets / equipment (ASSET-02..05). Write: DISPATCHER/ADMIN. Read: staff, customer."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession, OrgCtx, StaffCtx
from app.models.enums import AssetStatus
from app.schemas import assets as s
from app.schemas.common import Page, PageParams, page_params
from app.services import assets as svc

router = APIRouter(prefix="/assets", tags=["assets"])
Paging = Annotated[PageParams, Depends(page_params)]


@router.get("", response_model=Page[s.AssetOut])
def list_assets(
    ctx: OrgCtx,
    db: DbSession,
    page: Paging,
    property_id: uuid.UUID | None = None,
    status: AssetStatus | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[s.AssetOut]:
    return svc.list_assets(db, ctx, page, property_id=property_id, status=status, q=q)


@router.post("", response_model=s.AssetOut, status_code=201)
def create_asset(body: s.AssetIn, ctx: StaffCtx, db: DbSession) -> s.AssetOut:
    """Code is unique inside the organization (409 ASSET_CODE_TAKEN)."""
    return svc.create_asset(db, ctx, body)


@router.get("/{asset_id}", response_model=s.AssetDetail)
def get_asset(asset_id: uuid.UUID, ctx: OrgCtx, db: DbSession) -> s.AssetDetail:
    """Asset page: open work, last completed service, next planned service (ASSET-05)."""
    return svc.get_asset_detail(db, ctx, asset_id)


@router.patch("/{asset_id}", response_model=s.AssetOut)
def patch_asset(
    asset_id: uuid.UUID, body: s.AssetPatch, ctx: StaffCtx, db: DbSession
) -> s.AssetOut:
    """Edit fields or change status. RETIRED is final (409 ASSET_RETIRED)."""
    return svc.update_asset(db, ctx, asset_id, body)


@router.get("/{asset_id}/history", response_model=Page[s.AssetHistoryEntry])
def asset_history(
    asset_id: uuid.UUID, ctx: OrgCtx, db: DbSession, page: Paging
) -> Page[s.AssetHistoryEntry]:
    """Asset history, newest first (ASSET-04)."""
    return svc.list_asset_history(db, ctx, asset_id, page)
