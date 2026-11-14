"""Uploaded images (COMM-05/06): upload, list, download through an authorized endpoint."""

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse

from app.api.deps import DbSession, OrgCtx, OrgCtxHeaderOrQuery
from app.core.config import get_settings
from app.core.errors import ApiError
from app.models.enums import FileKind
from app.schemas.files import FileOut
from app.services import files as svc

router = APIRouter(tags=["files"])

_CHUNK = 64 * 1024


def _read_limited(upload: UploadFile, limit: int) -> bytes:
    """Read at most `limit` bytes; one byte more means the file is too large."""
    parts: list[bytes] = []
    size = 0
    while chunk := upload.file.read(_CHUNK):
        size += len(chunk)
        if size > limit:
            raise ApiError(
                413,
                "FILE_TOO_LARGE",
                f"A file may be at most {limit} bytes",
                {"max_bytes": limit},
            )
        parts.append(chunk)
    return b"".join(parts)


@router.post("/requests/{request_id}/files", response_model=FileOut, status_code=201)
def upload_file(
    request_id: uuid.UUID,
    ctx: OrgCtx,
    db: DbSession,
    file: Annotated[UploadFile, File(description="JPEG, PNG or WebP, at most 10 MiB")],
    client_command_id: Annotated[
        uuid.UUID,
        Form(
            description="Client-generated id; a retry with the same id and the same file "
            "returns the original upload"
        ),
    ],
    kind: Annotated[FileKind, Form()] = FileKind.NOTE,
) -> FileOut:
    """Upload an image.

    - `REQUEST`: the customer's photo of the problem, at most 3 per request (409);
    - `EVIDENCE`: the assigned technician's photo of the work (IN_PROGRESS/BLOCKED); at
      least one from the current visit is needed to complete the request (LIFE-05);
    - `NOTE`: an attachment, then passed in `attachment_ids` of a new note.

    The content is checked with Pillow: a renamed text file -> 422 INVALID_IMAGE, over
    10 MiB -> 413 FILE_TOO_LARGE, too many pixels -> 422 IMAGE_TOO_LARGE.
    """
    data = _read_limited(file, get_settings().max_upload_bytes)
    return svc.upload(
        db,
        ctx,
        request_id,
        kind=kind,
        client_command_id=client_command_id,
        original_name=file.filename,
        data=data,
    )


@router.get("/requests/{request_id}/files", response_model=list[FileOut])
def list_files(request_id: uuid.UUID, ctx: OrgCtx, db: DbSession) -> list[FileOut]:
    """Files of a request the caller may see (at most 3 customer photos + work photos +
    note attachments)."""
    return svc.list_files(db, ctx, request_id)


@router.get(
    "/files/{file_id}/content",
    response_class=FileResponse,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}, "image/webp": {}}}},
)
def file_content(file_id: uuid.UUID, ctx: OrgCtxHeaderOrQuery, db: DbSession) -> FileResponse:
    """The image bytes, only for users who may see the file (else 404). The org may be
    given as `?org_id=` so that an `<img>` tag with the session cookie can load it."""
    row = svc.visible_file(db, ctx, file_id)
    path = svc.file_path(row)
    if not path.is_file():
        raise ApiError(404, "FILE_NOT_FOUND", "File not found")
    return FileResponse(
        path,
        media_type=row.content_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=3600",
            "Content-Disposition": "inline",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )
