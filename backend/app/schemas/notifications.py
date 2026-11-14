"""Notifications of the current user in the selected org (COMM-03/04)."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.schemas.common import Page


class NotificationOut(BaseModel):
    id: uuid.UUID
    type: str
    title: str
    request_id: uuid.UUID | None
    payload: dict[str, Any]
    created_at: datetime
    read_at: datetime | None


class NotificationPage(Page[NotificationOut]):
    unread_count: int


class ReadAllOut(BaseModel):
    marked_read: int
    unread_count: int
