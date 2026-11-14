"""Inventory (INV-01..06): items and restocks; material write-off on a request."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import AdminCtx, DbSession, InventoryReadCtx, OrgCtx, TechnicianCtx
from app.schemas import inventory as s
from app.schemas.common import Page, PageParams, page_params
from app.services import inventory as svc

router = APIRouter(tags=["inventory"])
Paging = Annotated[PageParams, Depends(page_params)]


@router.get("/inventory/items", response_model=Page[s.ItemOut])
def list_items(
    ctx: InventoryReadCtx,
    db: DbSession,
    page: Paging,
    low_stock: bool = False,
    q: Annotated[str | None, Query(max_length=100)] = None,
    include_inactive: bool = False,
) -> Page[s.ItemOut]:
    """Items of the org. `low_stock=true`: on hand <= reorder threshold (INV-06).
    Staff and technicians; technicians never see inactive items."""
    return svc.list_items(
        db, ctx, page, low_stock=low_stock, q=q, include_inactive=include_inactive
    )


@router.post("/inventory/items", response_model=s.ItemOut, status_code=201)
def create_item(body: s.ItemCreate, ctx: AdminCtx, db: DbSession) -> s.ItemOut:
    """Admin adds an item; the code is unique in the org (409 ITEM_CODE_TAKEN)."""
    return svc.create_item(db, ctx, body)


@router.get("/inventory/items/{item_id}", response_model=s.ItemOut)
def get_item(item_id: uuid.UUID, ctx: InventoryReadCtx, db: DbSession) -> s.ItemOut:
    return svc.get_item(db, ctx, item_id)


@router.patch("/inventory/items/{item_id}", response_model=s.ItemOut)
def update_item(item_id: uuid.UUID, body: s.ItemUpdate, ctx: AdminCtx, db: DbSession) -> s.ItemOut:
    """Name, unit, threshold, price, active flag. Stock changes only through restocks
    and write-offs; a new price applies to future write-offs only."""
    return svc.update_item(db, ctx, item_id, body)


@router.post("/inventory/items/{item_id}/restocks", response_model=s.RestockOut, status_code=201)
def restock(item_id: uuid.UUID, body: s.RestockIn, ctx: AdminCtx, db: DbSession) -> s.RestockOut:
    """Add stock with a reason (INV-02)."""
    return svc.restock(db, ctx, item_id, body)


@router.get("/inventory/items/{item_id}/restocks", response_model=Page[s.RestockOut])
def list_restocks(
    item_id: uuid.UUID, ctx: InventoryReadCtx, db: DbSession, page: Paging
) -> Page[s.RestockOut]:
    return svc.list_restocks(db, ctx, item_id, page)


@router.post("/requests/{request_id}/materials", response_model=s.MaterialUsageOut, status_code=201)
def use_material(
    request_id: uuid.UUID, body: s.MaterialUseIn, ctx: TechnicianCtx, db: DbSession
) -> s.MaterialUsageOut:
    """The assigned technician writes off stock to an IN_PROGRESS request (INV-03..05).
    Not enough stock -> 409 INSUFFICIENT_STOCK, nothing changes. Idempotent by
    `client_command_id`."""
    return svc.use_material(db, ctx, request_id, body)


@router.get("/requests/{request_id}/materials", response_model=Page[s.MaterialUsageOut])
def list_materials(
    request_id: uuid.UUID, ctx: OrgCtx, db: DbSession, page: Paging
) -> Page[s.MaterialUsageOut]:
    """Materials used on a request, with the unit price at the time of use."""
    return svc.list_usages(db, ctx, request_id, page)
