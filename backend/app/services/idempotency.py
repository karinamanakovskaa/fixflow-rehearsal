"""Idempotent commands (API-03/04, SEC-07).

A client attaches a stable command id to a retryable command: the `client_command_id`
body field (required for notes and material usage) or the `Idempotency-Key` header
(optional for assignment, reschedule and estimate decisions).

`run()` gives every such command the same behaviour:

1. take a PostgreSQL advisory lock on (org, user, scope, key) for the rest of the
   transaction, so two copies of one command (double click, offline replay, two API
   workers) are handled one after the other, never in parallel;
2. look the key up in `idempotency_keys`:
   - same payload hash -> return the stored original response, do nothing again;
   - another payload hash -> `409 IDEMPOTENCY_KEY_REUSED`;
3. otherwise run the command, store its response next to the key and commit both in
   ONE transaction: either the effect and the key exist together, or neither does.

Only successful responses are stored. A failed command (409, 422, ...) leaves nothing, so
a retry is evaluated again against the current state. Everything lives in the database;
nothing depends on the memory of one process.
"""

import hashlib
import json
import uuid
from collections.abc import Callable, Mapping
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.models import IdempotencyKey


def _canonical(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Mapping):
        return {str(k): _canonical(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_canonical(v) for v in value]
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    return value


def payload_hash(payload: Mapping[str, Any]) -> str:
    """SHA-256 of the canonical JSON of the command (keys sorted, UUIDs as text)."""
    text = json.dumps(_canonical(payload), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def key_reused_error(scope: str) -> ApiError:
    return ApiError(
        409,
        "IDEMPOTENCY_KEY_REUSED",
        "This command id was already used for a different command",
        {"scope": scope},
    )


def _lock(db: Session, ctx: OrgContext, scope: str, key: str) -> None:
    lock_name = f"idem|{ctx.org_id}|{ctx.user_id}|{scope}|{key}"
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock_name, 0))))


def _stored(db: Session, ctx: OrgContext, scope: str, key: str) -> IdempotencyKey | None:
    return db.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.organization_id == ctx.org_id,
            IdempotencyKey.user_id == ctx.user_id,
            IdempotencyKey.scope == scope,
            IdempotencyKey.key == key,
        )
    )


def run[M: BaseModel](
    db: Session,
    ctx: OrgContext,
    *,
    scope: str,
    key: str | uuid.UUID | None,
    payload: Mapping[str, Any],
    execute: Callable[[], M],
    out_model: type[M],
    status_code: int = 200,
    commit: Callable[[Session], None] | None = None,
) -> M:
    """Run `execute` at most once per (org, user, scope, key) and payload.

    `execute` changes the database and builds the response, but never commits.
    `commit` lets a caller translate constraint violations of its own (e.g. the
    assignment overlap -> 409 ASSIGNMENT_CONFLICT); default is `db.commit()`.
    """
    do_commit = commit or (lambda session: session.commit())
    if key is None:
        try:
            result = execute()
        except Exception:
            db.rollback()
            raise
        do_commit(db)
        return result

    key_text = str(key)
    digest = payload_hash(payload)
    try:
        _lock(db, ctx, scope, key_text)
        stored = _stored(db, ctx, scope, key_text)
        if stored is not None:
            if stored.payload_hash != digest:
                raise key_reused_error(scope)
            result = out_model.model_validate(stored.response_body)
            db.rollback()  # read-only replay: release the advisory lock
            return result

        result = execute()
        db.add(
            IdempotencyKey(
                organization_id=ctx.org_id,
                user_id=ctx.user_id,
                scope=scope,
                key=key_text,
                payload_hash=digest,
                response_status=status_code,
                response_body=result.model_dump(mode="json"),
            )
        )
    except Exception:
        db.rollback()
        raise
    do_commit(db)
    return result
