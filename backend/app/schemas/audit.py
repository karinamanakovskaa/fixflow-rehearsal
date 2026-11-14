"""Audit feed (ORG-05)."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AuditEventOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    actor_user_id: uuid.UUID | None
    actor_name: str | None
    action: str
    object_type: str
    object_id: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    request_id: str | None
    ip: str | None


class AuditFacetsOut(BaseModel):
    """Distinct values present in this organization's feed, for filter drop-downs."""

    actions: list[str]
    object_types: list[str]
