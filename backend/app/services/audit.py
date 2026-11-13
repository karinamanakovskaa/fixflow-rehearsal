"""Append-only audit trail (ORG-05, AUTH-05).

Audit rows are written in the same transaction as the change they describe, so a change
without its audit event (or the reverse) cannot be committed. Snapshots contain only
whitelisted, JSON-safe fields; anything that looks like a secret is dropped.
"""

import uuid
from collections.abc import Iterable
from datetime import date, datetime, time
from enum import Enum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, OrganizationMembership

_SECRET_MARKERS = ("password", "token", "secret", "hash")


def _json_safe(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, list | tuple | set):
        return [_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    return value


def safe_snapshot(source: Any, fields: Iterable[str]) -> dict[str, Any]:
    """Pick `fields` from an ORM object or dict, JSON-safe, secrets removed."""
    out: dict[str, Any] = {}
    for name in fields:
        if any(marker in name.lower() for marker in _SECRET_MARKERS):
            continue
        value = source.get(name) if isinstance(source, dict) else getattr(source, name, None)
        out[name] = _json_safe(value)
    return out


def scrub(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Drop secret-looking keys from a free-form dict."""
    if data is None:
        return None
    return {
        k: _json_safe(v)
        for k, v in data.items()
        if not any(marker in k.lower() for marker in _SECRET_MARKERS)
    }


def record_audit(
    db: Session,
    *,
    organization_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    action: str,
    object_type: str,
    object_id: uuid.UUID | str | None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    request_id: str | None = None,
    ip: str | None = None,
) -> AuditEvent:
    event = AuditEvent(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action,
        object_type=object_type,
        object_id=str(object_id) if object_id is not None else None,
        before=scrub(before),
        after=scrub(after),
        request_id=request_id,
        ip=ip,
    )
    db.add(event)
    return event


def record_user_event(
    db: Session,
    *,
    user_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    action: str,
    after: dict[str, Any] | None = None,
    request_id: str | None = None,
    ip: str | None = None,
) -> None:
    """Audit an account-level event (login failure, logout, session revocation).

    It is written into every organization where the user has an active membership, so
    each org admin sees events of their own staff only. A user without any active
    membership (e.g. just disabled) -> every org they belonged to. Unknown user -> NULL.
    """
    org_ids: list[uuid.UUID | None] = []
    if user_id is not None:
        rows = db.execute(
            select(OrganizationMembership.organization_id, OrganizationMembership.is_active)
            .where(OrganizationMembership.user_id == user_id)
            .order_by(OrganizationMembership.organization_id)
        ).all()
        active = [org_id for org_id, is_active in rows if is_active]
        org_ids = list(active or [org_id for org_id, _ in rows])
    for org_id in org_ids or [None]:
        record_audit(
            db,
            organization_id=org_id,
            actor_user_id=actor_user_id,
            action=action,
            object_type="user",
            object_id=user_id,
            after=after,
            request_id=request_id,
            ip=ip,
        )
