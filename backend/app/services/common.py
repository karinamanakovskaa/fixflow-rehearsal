"""Helpers shared by all org-scoped services: org-filtered lookups, audit, pagination."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.models.base import OrgScopedMixin
from app.schemas.common import PageParams
from app.services.audit import record_audit


def utcnow() -> datetime:
    return datetime.now(UTC)


def audit(
    db: Session,
    ctx: OrgContext,
    action: str,
    object_type: str,
    object_id: uuid.UUID | None,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    """Audit event of the current user in the current org (same transaction as the change)."""
    record_audit(
        db,
        organization_id=ctx.org_id,
        actor_user_id=ctx.user_id,
        action=action,
        object_type=object_type,
        object_id=object_id,
        before=before,
        after=after,
        request_id=ctx.auth.request_id,
        ip=ctx.auth.ip,
    )


def get_in_org[M: OrgScopedMixin](
    db: Session,
    model: type[M],
    obj_id: uuid.UUID,
    ctx: OrgContext,
    *,
    lock: bool = False,
    not_found_code: str = "NOT_FOUND",
) -> M:
    """Load a row of the caller's org. Another org's id is "not found" (404), never 403."""
    stmt = select(model).where(model.id == obj_id, model.organization_id == ctx.org_id)
    if lock:
        stmt = stmt.with_for_update()
    obj = db.scalar(stmt)
    if obj is None:
        raise ApiError(404, not_found_code, f"{model.__name__} not found")
    return obj


def commit_or_conflict(db: Session, code: str, message: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, code, message) from exc


def count_and_page[S: Select[*tuple[Any, ...]]](
    db: Session, stmt: S, page: PageParams
) -> tuple[int, S]:
    """Total row count of `stmt` and the same statement limited to one page."""
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    return total, stmt.limit(page.limit).offset(page.offset)


def escape_like(value: str) -> str:
    """Escape LIKE wildcards so user input is matched literally (use with escape='\\\\')."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
