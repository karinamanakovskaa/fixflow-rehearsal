"""SLA overdue queue (SLA-06). The scan itself is the CLI command `sla-scan` (SLA-07)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import DbSession, StaffCtx
from app.schemas.common import Page, PageParams, page_params
from app.schemas.sla import OverdueItem
from app.services import sla

router = APIRouter(tags=["sla"])
Paging = Annotated[PageParams, Depends(page_params)]


@router.get("/sla/overdue", response_model=Page[OverdueItem])
def overdue_queue(ctx: StaffCtx, db: DbSession, page: Paging) -> Page[OverdueItem]:
    """Open requests of this org whose SLA deadline has passed, oldest deadline first.

    Dispatchers and admins only. `escalated_at` is set once `sla-scan` has escalated it.
    """
    return sla.overdue_queue(db, ctx.org_id, page)
