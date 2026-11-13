"""Properties (ASSET-01). Write: DISPATCHER/ADMIN. Read: staff, customer (own sites)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession, OrgCtx, StaffCtx
from app.schemas import assets as s
from app.schemas.common import Page, PageParams, page_params
from app.services import assets as svc

router = APIRouter(prefix="/properties", tags=["properties"])
Paging = Annotated[PageParams, Depends(page_params)]


@router.get("", response_model=Page[s.PropertyOut])
def list_properties(
    ctx: OrgCtx,
    db: DbSession,
    page: Paging,
    q: Annotated[str | None, Query(max_length=100)] = None,
    is_active: bool | None = None,
) -> Page[s.PropertyOut]:
    """Staff: every site of the org. Customer: own active sites. Technician: 403."""
    return svc.list_properties(db, ctx, page, q=q, is_active=is_active)


@router.post("", response_model=s.PropertyOut, status_code=201)
def create_property(body: s.PropertyIn, ctx: StaffCtx, db: DbSession) -> s.PropertyOut:
    return svc.create_property(db, ctx, body)


@router.get("/{property_id}", response_model=s.PropertyOut)
def get_property(property_id: uuid.UUID, ctx: OrgCtx, db: DbSession) -> s.PropertyOut:
    return s.PropertyOut.model_validate(svc.get_visible_property(db, ctx, property_id))


@router.patch("/{property_id}", response_model=s.PropertyOut)
def patch_property(
    property_id: uuid.UUID, body: s.PropertyPatch, ctx: StaffCtx, db: DbSession
) -> s.PropertyOut:
    """Edit or deactivate (`is_active: false`); referenced sites are never deleted."""
    return svc.update_property(db, ctx, property_id, body)
