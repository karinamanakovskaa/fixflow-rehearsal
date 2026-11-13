"""Work notes on a request (COMM-01/02).

- PUBLIC notes are visible to everyone who sees the request; INTERNAL notes only to
  staff and technicians. A customer can neither read nor write internal notes.
- Notes are immutable: there is no edit or delete endpoint, and the database rejects
  UPDATE/DELETE on `work_notes` (trigger, migration 0005).
- Creating a note is idempotent by the client's `client_command_id` (API-03/04), through
  the shared `services/idempotency.py`: an offline retry never creates a second note.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.domain import lifecycle
from app.models import User, WorkNote
from app.models.enums import NoteVisibility, Role
from app.schemas import requests as s
from app.schemas.common import Page, PageParams
from app.services import idempotency
from app.services.common import count_and_page
from app.services.request_access import get_visible_request

NOTE_SCOPE = "note.create"


def note_out(note: WorkNote, author_name: str | None = None) -> s.NoteOut:
    return s.NoteOut(
        id=note.id,
        request_id=note.request_id,
        kind=note.kind,
        visibility=NoteVisibility(note.visibility),
        body=note.body,
        author_user_id=note.author_user_id,
        author_name=author_name,
        created_at=note.created_at,
    )


def add_note(
    db: Session,
    ctx: OrgContext,
    request_id: uuid.UUID,
    *,
    body: str,
    visibility: NoteVisibility,
    client_command_id: uuid.UUID,
    kind: str = "NOTE",
) -> s.NoteOut:
    """Append a note. Same command id + same content -> the original note;
    same id + other content -> 409 IDEMPOTENCY_KEY_REUSED."""
    if ctx.role is Role.CUSTOMER and visibility is NoteVisibility.INTERNAL:
        raise ApiError(403, "INTERNAL_NOTE_FORBIDDEN", "Customers can only add public notes")
    payload = {
        "request_id": request_id,
        "kind": kind,
        "visibility": visibility.value,
        "body": body,
    }

    def execute() -> s.NoteOut:
        req = get_visible_request(db, ctx, request_id)
        if lifecycle.is_final(req.status):
            raise ApiError(409, "REQUEST_FINAL", f"A {req.status} request can no longer be changed")
        note = WorkNote(
            organization_id=ctx.org_id,
            request_id=req.id,
            author_user_id=ctx.user_id,
            visibility=visibility.value,
            kind=kind,
            body=body,
            client_command_id=client_command_id,
            payload_hash=idempotency.payload_hash(payload),
        )
        db.add(note)
        try:
            db.flush()
        except IntegrityError as exc:
            # The id is already used by another user's note in this org.
            db.rollback()
            raise idempotency.key_reused_error(NOTE_SCOPE) from exc
        return note_out(note, ctx.user.full_name)

    return idempotency.run(
        db,
        ctx,
        scope=NOTE_SCOPE,
        key=client_command_id,
        payload=payload,
        execute=execute,
        out_model=s.NoteOut,
        status_code=201,
    )


def list_notes(
    db: Session, ctx: OrgContext, request_id: uuid.UUID, page: PageParams
) -> Page[s.NoteOut]:
    """Notes of a visible request, oldest first. Customers get PUBLIC notes only."""
    req = get_visible_request(db, ctx, request_id)
    stmt = select(WorkNote, User.full_name).join(User, User.id == WorkNote.author_user_id)
    stmt = stmt.where(WorkNote.organization_id == ctx.org_id, WorkNote.request_id == req.id)
    if ctx.role is Role.CUSTOMER:
        stmt = stmt.where(WorkNote.visibility == NoteVisibility.PUBLIC.value)
    total, stmt = count_and_page(db, stmt.order_by(WorkNote.created_at, WorkNote.id), page)
    items = [note_out(note, name) for note, name in db.execute(stmt).all()]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)
