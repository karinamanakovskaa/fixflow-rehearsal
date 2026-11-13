"""Notifications of the current user in the selected org (COMM-03/04)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import DbSession, OrgCtx
from app.schemas.common import PageParams, page_params
from app.schemas.notifications import NotificationOut, NotificationPage, ReadAllOut
from app.services import notifications as svc

router = APIRouter(tags=["notifications"])
Paging = Annotated[PageParams, Depends(page_params)]


@router.get("/notifications", response_model=NotificationPage)
def list_notifications(
    ctx: OrgCtx, db: DbSession, page: Paging, unread: bool = False
) -> NotificationPage:
    """Own notifications in this org, newest first, with the unread counter."""
    return svc.list_notifications(db, ctx, page, unread_only=unread)


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_read(notification_id: uuid.UUID, ctx: OrgCtx, db: DbSession) -> NotificationOut:
    """Mark as read. Safe to repeat: the first read time is kept. Someone else's -> 404."""
    return svc.mark_read(db, ctx, notification_id)


@router.post("/notifications/read-all", response_model=ReadAllOut)
def mark_all_read(ctx: OrgCtx, db: DbSession) -> ReadAllOut:
    return svc.mark_all_read(db, ctx)
