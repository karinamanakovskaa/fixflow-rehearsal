"""Live updates over Server-Sent Events (API-06).

`GET /api/v1/events/stream` keeps one HTTP response open and writes events of the
selected org that the caller may see:

- `ready` first: the client (re)fetches the canonical state now;
- `request.changed`, `note.created`, `file.added`: hints to refetch a request;
- `notification.created`: only to its recipient;
- `resync`: events may have been missed (listener reconnect, slow client) -> refetch all;
- `session_ended`: the session was revoked/expired or the membership disabled.

Every `sse_heartbeat_seconds` the stream sends a comment line and re-checks the session
and the membership in the database, so a revoked session stops receiving events.
The DB session is not held open while waiting, so open streams do not use up the pool.
"""

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import DbSession, OrgCtxHeaderOrQuery, get_auth, get_org_context
from app.core.config import get_settings
from app.core.errors import ApiError
from app.models.enums import Role
from app.services.events import EventBroker, get_broker, visible_to

router = APIRouter(tags=["events"])

STAFF_ROLES = frozenset({Role.DISPATCHER, Role.ADMIN})
PUBLIC_FIELDS = ("id", "type", "request_id", "data", "at")


def sse_message(event: str, data: dict[str, Any], event_id: str | None = None) -> str:
    lines = [f"event: {event}"]
    if event_id:
        lines.append(f"id: {event_id}")
    lines.append(f"data: {json.dumps(data, separators=(',', ':'))}")
    return "\n".join(lines) + "\n\n"


def _current_role(db: Session, request: Request, org_id: uuid.UUID) -> Role | None:
    """Re-check session + membership; None if the caller may no longer listen."""
    try:
        auth = get_auth(request, db)
        return get_org_context(auth, db, str(org_id)).role
    except ApiError:
        return None
    finally:
        db.close()


@router.get(
    "/events/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def event_stream(
    request: Request,
    ctx: OrgCtxHeaderOrQuery,
    db: DbSession,
    broker: Annotated[EventBroker, Depends(get_broker)],
) -> StreamingResponse:
    """Live events of the org for the current user. Use `?org_id=` with EventSource
    (it cannot send X-Org-Id); the session cookie or a Bearer token authenticates."""
    org_id, user_id = ctx.org_id, ctx.user_id
    role: Role | None = ctx.role
    await run_in_threadpool(db.close)  # do not keep a DB connection for the whole stream
    heartbeat = get_settings().sse_heartbeat_seconds
    sub = broker.subscribe(org_id)

    async def generate() -> AsyncIterator[str]:
        nonlocal role
        last_check = time.monotonic()
        try:
            yield "retry: 3000\n\n"
            yield sse_message("ready", {"org_id": str(org_id), "user_id": str(user_id)})
            while True:
                event: dict[str, Any] | None
                try:
                    event = await asyncio.wait_for(sub.queue.get(), timeout=heartbeat)
                except TimeoutError:
                    event = None
                if time.monotonic() - last_check >= heartbeat:
                    role = await run_in_threadpool(_current_role, db, request, org_id)
                    last_check = time.monotonic()
                    if role is None:
                        yield sse_message("session_ended", {})
                        return
                if event is None:
                    yield ": ping\n\n"
                    continue
                if sub.overflowed or event.get("type") == "resync":
                    sub.overflowed = False
                    while not sub.queue.empty():
                        sub.queue.get_nowait()
                    yield sse_message("resync", {})
                    continue
                if visible_to(event, user_id, role in STAFF_ROLES):
                    public = {k: event.get(k) for k in PUBLIC_FIELDS}
                    yield sse_message(str(event["type"]), public, str(event["id"]))
        finally:
            broker.unsubscribe(sub)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
