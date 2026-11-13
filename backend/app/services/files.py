"""Uploaded images (COMM-05/06, SEC-04, REQ-01, LIFE-05).

Upload, in this order:

1. the endpoint reads at most `max_upload_bytes + 1` bytes (413 if more);
2. `inspect_image()` opens the bytes with Pillow, restricted to JPEG/PNG/WebP decoders,
   checks the pixel size BEFORE decoding (decompression bombs), then fully decodes the
   image. The content type is the format Pillow found, never the file name or the
   client's Content-Type. Anything else -> 422;
3. inside one idempotent command (`services/idempotency.py`, key = `client_command_id`):
   lock the request row, check who may upload which kind, count the photos, write the
   bytes to `<upload_dir>/<org_id>/<uuid>.part`, fsync, rename to the final name, insert
   the row + audit, commit.

A row exists only for a file that is completely on disk, and if the transaction fails
the written file is deleted again: a failed upload never leaves a visible half-record.
File names on disk are generated UUIDs; the client's file name is stored only as text.
Bytes are served only by `GET /files/{id}/content` after the same visibility checks as
the request (`visible_file`).
"""

import hashlib
import io
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.context import OrgContext
from app.core.errors import ApiError
from app.domain import lifecycle
from app.models import Assignment, EvidenceFile, ServiceRequest, User, WorkNote
from app.models.enums import FileKind, NoteVisibility, RequestStatus, Role
from app.schemas.files import FileOut
from app.services import events, idempotency
from app.services.common import audit
from app.services.request_access import (
    active_assignment,
    get_visible_request,
    technician_profile_id,
)

UPLOAD_SCOPE = "file.upload"
MAX_REQUEST_PHOTOS = 3  # REQ-01
MAX_PENDING_NOTE_FILES = 3  # unlinked note attachments per user and request
MAX_NOTE_ATTACHMENTS = 3
EVIDENCE_STATUSES = (RequestStatus.IN_PROGRESS.value, RequestStatus.BLOCKED.value)

# Pillow format -> (content type, file extension). Only these decoders are ever used.
FORMATS: dict[str, tuple[str, str]] = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}


@dataclass(frozen=True)
class ImageInfo:
    content_type: str
    extension: str
    width: int
    height: int


# --- validation -------------------------------------------------------------------------------


def inspect_image(data: bytes, *, max_side: int, max_pixels: int) -> ImageInfo:
    """Accept only a real, fully decodable JPEG/PNG/WebP within the size limits."""
    if not data:
        raise ApiError(422, "INVALID_IMAGE", "The file is empty")
    # Pillow's own bomb guard: refuse to decode more pixels than we allow.
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(io.BytesIO(data), formats=list(FORMATS)) as img:
            fmt = img.format or ""
            width, height = img.size
            _check_dimensions(width, height, max_side=max_side, max_pixels=max_pixels)
            img.verify()  # structure / checksums
        with Image.open(io.BytesIO(data), formats=list(FORMATS)) as img:
            img.load()  # full decode: truncated or corrupt pixel data fails here
    except ApiError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise _too_large(max_side, max_pixels) from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError) as exc:
        raise ApiError(
            422,
            "INVALID_IMAGE",
            "The file is not a valid JPEG, PNG or WebP image",
            {"allowed": sorted(ct for ct, _ in FORMATS.values())},
        ) from exc
    if fmt not in FORMATS:
        raise ApiError(422, "INVALID_IMAGE", "The file is not a valid JPEG, PNG or WebP image")
    content_type, extension = FORMATS[fmt]
    return ImageInfo(content_type, extension, width, height)


def _check_dimensions(width: int, height: int, *, max_side: int, max_pixels: int) -> None:
    if width <= 0 or height <= 0:
        raise ApiError(422, "INVALID_IMAGE", "The image has no pixels")
    if width > max_side or height > max_side or width * height > max_pixels:
        raise _too_large(max_side, max_pixels, width=width, height=height)


def _too_large(max_side: int, max_pixels: int, **size: int) -> ApiError:
    return ApiError(
        422,
        "IMAGE_TOO_LARGE",
        "The image dimensions are too large",
        {"max_side": max_side, "max_pixels": max_pixels, **size},
    )


_UNSAFE_NAME = re.compile(r"[\x00-\x1f\x7f/\\]+")


def clean_original_name(name: str | None) -> str:
    """The client's file name, kept only as display text (never used as a path)."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return _UNSAFE_NAME.sub("_", base).strip()[:255]


# --- storage ----------------------------------------------------------------------------------


def upload_root() -> Path:
    return Path(get_settings().upload_dir).resolve()


def file_path(row: EvidenceFile) -> Path:
    """Disk path of a stored file. Both parts come from the server (org UUID, generated name)."""
    root = upload_root()
    path = (root / str(row.organization_id) / row.storage_name).resolve()
    if not path.is_relative_to(root):  # defence in depth; names are generated by us
        raise ApiError(404, "FILE_NOT_FOUND", "File not found")
    return path


def _write_atomically(directory: Path, name: str, data: bytes) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    final = directory / name
    tmp = directory / f"{name}.part"
    with open(tmp, "xb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, final)
    return final


# --- visibility -------------------------------------------------------------------------------


def _visibility_filter(ctx: OrgContext) -> ColumnElement[bool]:
    """Which files of a visible request the caller may see.

    Request and evidence photos: everyone who sees the request. Note attachments: like
    their note (customers never see INTERNAL ones); before a note claims it, only the
    uploader sees an attachment.
    """
    linked_note_ok: ColumnElement[bool] = EvidenceFile.note_id.is_not(None)
    if ctx.role is Role.CUSTOMER:
        linked_note_ok = and_(linked_note_ok, WorkNote.visibility == NoteVisibility.PUBLIC.value)
    return or_(
        EvidenceFile.kind != FileKind.NOTE.value,
        and_(EvidenceFile.note_id.is_(None), EvidenceFile.uploaded_by_user_id == ctx.user_id),
        linked_note_ok,
    )


def _visible_files_stmt(ctx: OrgContext, request_id: uuid.UUID):
    return (
        select(EvidenceFile, User.full_name)
        .join(User, User.id == EvidenceFile.uploaded_by_user_id)
        .outerjoin(
            WorkNote,
            and_(
                WorkNote.id == EvidenceFile.note_id,
                WorkNote.organization_id == EvidenceFile.organization_id,
            ),
        )
        .where(
            EvidenceFile.organization_id == ctx.org_id,
            EvidenceFile.request_id == request_id,
            _visibility_filter(ctx),
        )
    )


def file_out(row: EvidenceFile, uploader_name: str | None = None) -> FileOut:
    return FileOut(
        id=row.id,
        request_id=row.request_id,
        kind=FileKind(row.kind),
        note_id=row.note_id,
        content_type=row.content_type,
        size_bytes=row.size_bytes,
        width=row.width,
        height=row.height,
        original_name=row.original_name,
        uploaded_by_user_id=row.uploaded_by_user_id,
        uploaded_by_name=uploader_name,
        created_at=row.created_at,
        content_url=f"/api/v1/files/{row.id}/content",
    )


def list_request_files(db: Session, ctx: OrgContext, req: ServiceRequest) -> list[FileOut]:
    """Files of a request the caller may see (the request itself is already visible)."""
    rows = db.execute(
        _visible_files_stmt(ctx, req.id).order_by(EvidenceFile.created_at, EvidenceFile.id)
    ).all()
    return [file_out(f, name) for f, name in rows]


def list_files(db: Session, ctx: OrgContext, request_id: uuid.UUID) -> list[FileOut]:
    req = get_visible_request(db, ctx, request_id)
    return list_request_files(db, ctx, req)


def visible_file(db: Session, ctx: OrgContext, file_id: uuid.UUID) -> EvidenceFile:
    """The file if the caller may see it; otherwise 404 (other org, other customer,
    request not assigned to this technician, internal note, someone's pending upload)."""
    not_found = ApiError(404, "FILE_NOT_FOUND", "File not found")
    request_id = db.scalar(
        select(EvidenceFile.request_id).where(
            EvidenceFile.id == file_id, EvidenceFile.organization_id == ctx.org_id
        )
    )
    if request_id is None:
        raise not_found
    try:
        get_visible_request(db, ctx, request_id)
    except ApiError as exc:
        raise not_found from exc
    row = db.execute(_visible_files_stmt(ctx, request_id).where(EvidenceFile.id == file_id)).first()
    if row is None:
        raise not_found
    return row[0]


def note_attachments(
    db: Session, ctx: OrgContext, note_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[FileOut]]:
    """Attachments of notes the caller already sees (one query for a page of notes)."""
    if not note_ids:
        return {}
    rows = db.execute(
        select(EvidenceFile, User.full_name)
        .join(User, User.id == EvidenceFile.uploaded_by_user_id)
        .where(EvidenceFile.organization_id == ctx.org_id, EvidenceFile.note_id.in_(note_ids))
        .order_by(EvidenceFile.created_at, EvidenceFile.id)
    ).all()
    out: dict[uuid.UUID, list[FileOut]] = {}
    for f, name in rows:
        if f.note_id is not None:
            out.setdefault(f.note_id, []).append(file_out(f, name))
    return out


# --- upload -----------------------------------------------------------------------------------


def _count(db: Session, *conditions: ColumnElement[bool]) -> int:
    return db.scalar(select(func.count()).select_from(EvidenceFile).where(*conditions)) or 0


def _check_upload_allowed(
    db: Session, ctx: OrgContext, req: ServiceRequest, kind: FileKind
) -> None:
    """Who may add which kind of file (the request row is locked by the caller, so the
    photo counters cannot be raced by parallel uploads, even across workers)."""
    if lifecycle.is_final(req.status):
        raise ApiError(409, "REQUEST_FINAL", f"A {req.status} request can no longer be changed")
    same_request = (
        EvidenceFile.organization_id == ctx.org_id,
        EvidenceFile.request_id == req.id,
    )
    if kind is FileKind.REQUEST:
        # REQ-01: the customer's photos of the problem (they only see their own requests).
        if ctx.role is not Role.CUSTOMER:
            raise ApiError(
                403, "FILE_KIND_FORBIDDEN", "Only the customer adds photos of the request"
            )
        if _count(db, *same_request, EvidenceFile.kind == kind.value) >= MAX_REQUEST_PHOTOS:
            raise ApiError(
                409,
                "TOO_MANY_PHOTOS",
                f"A request can have at most {MAX_REQUEST_PHOTOS} photos",
                {"max": MAX_REQUEST_PHOTOS},
            )
    elif kind is FileKind.EVIDENCE:
        # LIFE-05: photos of the work, by the technician holding the active visit.
        assignment = active_assignment(db, req)
        tech_id = technician_profile_id(db, ctx)
        if (
            ctx.role is not Role.TECHNICIAN
            or assignment is None
            or (assignment.technician_id != tech_id)
        ):
            raise ApiError(
                403,
                "NOT_ASSIGNED_TECHNICIAN",
                "Only the technician assigned to this request can add work photos",
            )
        if req.status not in EVIDENCE_STATUSES:
            raise ApiError(
                409,
                "REQUEST_NOT_IN_PROGRESS",
                "Work photos can be added only while work is in progress",
                {"status": req.status},
            )
    else:
        pending = _count(
            db,
            *same_request,
            EvidenceFile.kind == kind.value,
            EvidenceFile.note_id.is_(None),
            EvidenceFile.uploaded_by_user_id == ctx.user_id,
        )
        if pending >= MAX_PENDING_NOTE_FILES:
            raise ApiError(
                409,
                "TOO_MANY_PENDING_ATTACHMENTS",
                "Attach the uploaded files to a note before uploading more",
                {"max": MAX_PENDING_NOTE_FILES},
            )


def upload(
    db: Session,
    ctx: OrgContext,
    request_id: uuid.UUID,
    *,
    kind: FileKind,
    client_command_id: uuid.UUID,
    original_name: str | None,
    data: bytes,
) -> FileOut:
    """Store one image. Same command id + same bytes -> the original file (no new copy);
    same id + other bytes or kind -> 409 IDEMPOTENCY_KEY_REUSED."""
    settings = get_settings()
    info = inspect_image(
        data, max_side=settings.max_image_side, max_pixels=settings.max_image_pixels
    )
    digest = hashlib.sha256(data).hexdigest()
    payload = {"request_id": request_id, "kind": kind.value, "sha256": digest}
    written: list[Path] = []

    def execute() -> FileOut:
        req = get_visible_request(db, ctx, request_id, lock=True)
        _check_upload_allowed(db, ctx, req, kind)
        storage_name = f"{uuid.uuid4()}.{info.extension}"
        written.append(_write_atomically(upload_root() / str(ctx.org_id), storage_name, data))
        row = EvidenceFile(
            organization_id=ctx.org_id,
            request_id=req.id,
            kind=kind.value,
            uploaded_by_user_id=ctx.user_id,
            storage_name=storage_name,
            original_name=clean_original_name(original_name),
            content_type=info.content_type,
            size_bytes=len(data),
            width=info.width,
            height=info.height,
            client_command_id=client_command_id,
            payload_hash=idempotency.payload_hash(payload),
        )
        db.add(row)
        try:
            db.flush()
        except IntegrityError as exc:
            # The command id is already used by another user's upload in this org.
            db.rollback()
            raise idempotency.key_reused_error(UPLOAD_SCOPE) from exc
        audit(
            db,
            ctx,
            "file.uploaded",
            "evidence_file",
            row.id,
            None,
            {
                "request_id": req.id,
                "kind": kind.value,
                "content_type": info.content_type,
                "size_bytes": len(data),
                "sha256": digest,
            },
        )
        if kind is FileKind.NOTE:
            # Not attached yet: only the uploader sees it.
            events.publish(
                db,
                ctx.org_id,
                "file.added",
                request_id=req.id,
                audience=[ctx.user_id],
                staff=False,
                data={"file_id": str(row.id)},
            )
        else:
            events.publish(
                db,
                ctx.org_id,
                "file.added",
                request_id=req.id,
                audience=events.request_audience(db, req),
                data={"file_id": str(row.id), "kind": kind.value},
            )
        return file_out(row, ctx.user.full_name)

    try:
        return idempotency.run(
            db,
            ctx,
            scope=UPLOAD_SCOPE,
            key=client_command_id,
            payload=payload,
            execute=execute,
            out_model=FileOut,
            status_code=201,
        )
    except BaseException:
        # Nothing was committed: remove the bytes so no orphan stays on disk.
        for path in written:
            path.unlink(missing_ok=True)
        raise


# --- notes and completion ---------------------------------------------------------------------


def attach_to_note(
    db: Session, ctx: OrgContext, req: ServiceRequest, note: WorkNote, file_ids: list[uuid.UUID]
) -> list[FileOut]:
    """Link the caller's pending NOTE uploads of this request to a new note (same
    transaction as the note). Unknown/foreign ids -> 404, already used -> 409."""
    ids = list(dict.fromkeys(file_ids))
    if not ids:
        return []
    rows = db.scalars(
        select(EvidenceFile)
        .where(EvidenceFile.organization_id == ctx.org_id, EvidenceFile.id.in_(ids))
        .with_for_update()
    ).all()
    mine = [
        r
        for r in rows
        if r.request_id == req.id
        and r.uploaded_by_user_id == ctx.user_id
        and r.kind == FileKind.NOTE.value
    ]
    if len(mine) != len(ids):
        raise ApiError(404, "ATTACHMENT_NOT_FOUND", "Attachment not found")
    if any(r.note_id is not None for r in mine):
        raise ApiError(409, "ATTACHMENT_ALREADY_USED", "The file is already attached to a note")
    for r in mine:
        r.note_id = note.id
    db.flush()
    order = {fid: i for i, fid in enumerate(ids)}
    return [file_out(r, ctx.user.full_name) for r in sorted(mine, key=lambda r: order[r.id])]


def has_completion_photo(db: Session, assignment: Assignment | None) -> bool:
    """LIFE-05: the assigned technician added at least one photo during THIS visit
    (a work photo or an attachment of one of their notes). Customer photos and photos of
    an earlier visit (before a rework) do not count."""
    if assignment is None:
        return False
    tech_user = events.technician_user_id(db, assignment.technician_id)
    if tech_user is None:
        return False
    return (
        _count(
            db,
            EvidenceFile.organization_id == assignment.organization_id,
            EvidenceFile.request_id == assignment.request_id,
            EvidenceFile.uploaded_by_user_id == tech_user,
            EvidenceFile.created_at >= assignment.created_at,
            or_(
                EvidenceFile.kind == FileKind.EVIDENCE.value,
                and_(EvidenceFile.kind == FileKind.NOTE.value, EvidenceFile.note_id.is_not(None)),
            ),
        )
        > 0
    )
