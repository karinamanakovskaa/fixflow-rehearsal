"""Uploaded images (COMM-05/06)."""

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.enums import FileKind


class FileOut(BaseModel):
    id: uuid.UUID
    request_id: uuid.UUID
    kind: FileKind
    note_id: uuid.UUID | None
    content_type: str
    size_bytes: int
    width: int
    height: int
    original_name: str
    uploaded_by_user_id: uuid.UUID
    uploaded_by_name: str | None = None
    created_at: datetime
    # Relative URL of the bytes; needs the session and the org (header or `?org_id=`).
    content_url: str
