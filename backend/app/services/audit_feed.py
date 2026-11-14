"""Read-only audit feed of one organization (ORG-05). Admins only (router).

Rows are immutable (DB trigger, migration 0002) and already contain only whitelisted,
secret-free before/after snapshots (`services/audit.py`). Events without an organization
(e.g. failed login with an unknown email) never appear in any org feed.
"""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.domain.availability import local_day_bounds_utc
from app.models import AuditEvent, User
from app.schemas.audit import AuditEventOut, AuditFacetsOut
from app.schemas.common import Page, PageParams
from app.services.common import count_and_page


@dataclass(frozen=True)
class AuditFilters:
    actor_user_id: uuid.UUID | None = None
    action: str | None = None
    object_type: str | None = None
    object_id: str | None = None
    date_from: date | None = None
    date_to: date | None = None


def list_events(
    db: Session, ctx: OrgContext, f: AuditFilters, page: PageParams
) -> Page[AuditEventOut]:
    stmt = (
        select(AuditEvent, User.full_name)
        .outerjoin(User, User.id == AuditEvent.actor_user_id)
        .where(AuditEvent.organization_id == ctx.org_id)
    )
    if f.actor_user_id is not None:
        stmt = stmt.where(AuditEvent.actor_user_id == f.actor_user_id)
    if f.action:
        stmt = stmt.where(AuditEvent.action == f.action)
    if f.object_type:
        stmt = stmt.where(AuditEvent.object_type == f.object_type)
    if f.object_id:
        stmt = stmt.where(AuditEvent.object_id == f.object_id)
    if f.date_from and f.date_to and f.date_from > f.date_to:
        raise ApiError(422, "INVALID_PERIOD", "date_from must not be after date_to")
    # Dates are org-local days, inclusive.
    if f.date_from:
        start, _ = local_day_bounds_utc(f.date_from, 1, ctx.org.timezone)
        stmt = stmt.where(AuditEvent.created_at >= start)
    if f.date_to:
        _, end = local_day_bounds_utc(f.date_to, 1, ctx.org.timezone)
        stmt = stmt.where(AuditEvent.created_at < end)

    total, paged = count_and_page(
        db, stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id), page
    )
    items = [
        AuditEventOut(
            id=e.id,
            created_at=e.created_at,
            actor_user_id=e.actor_user_id,
            actor_name=name,
            action=e.action,
            object_type=e.object_type,
            object_id=e.object_id,
            before=e.before,
            after=e.after,
            request_id=e.request_id,
            ip=str(e.ip) if e.ip is not None else None,
        )
        for e, name in db.execute(paged).all()
    ]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


def facets(db: Session, ctx: OrgContext) -> AuditFacetsOut:
    """Every action and object type that occurs in this org's feed, sorted."""
    in_org = AuditEvent.organization_id == ctx.org_id
    actions = db.scalars(
        select(AuditEvent.action).where(in_org).distinct().order_by(AuditEvent.action)
    ).all()
    object_types = db.scalars(
        select(AuditEvent.object_type).where(in_org).distinct().order_by(AuditEvent.object_type)
    ).all()
    return AuditFacetsOut(actions=list(actions), object_types=list(object_types))
