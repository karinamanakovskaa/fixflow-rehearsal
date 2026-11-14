"""Properties and assets (ASSET-01..05).

Write access: DISPATCHER and ADMIN (enforced by the routers). Read access:
staff see every property/asset of the org; a customer sees only properties linked to
their own membership and the assets on them. Anything else is "not found" (404).
Every change writes an AuditEvent; asset changes also write AssetServiceHistory.
"""

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.domain.pm_schedule import next_occurrence
from app.models import (
    Asset,
    AssetServiceHistory,
    MaintenancePlan,
    OrganizationMembership,
    Property,
    ServiceRequest,
    User,
)
from app.models.enums import AssetStatus, RequestStatus, Role
from app.schemas import assets as s
from app.schemas.common import Page, PageParams
from app.services.audit import safe_snapshot
from app.services.common import audit, count_and_page, escape_like, get_in_org, utcnow

PROPERTY_FIELDS = ("name", "address", "access_instructions", "customer_membership_id", "is_active")
ASSET_FIELDS = (
    "property_id",
    "code",
    "name",
    "asset_type",
    "serial_number",
    "installed_on",
    "status",
    "notes",
)
STAFF_ROLES = frozenset({Role.DISPATCHER, Role.ADMIN})
# Requests that are still being worked on (asset page "open work").
OPEN_STATUSES = tuple(
    st.value
    for st in RequestStatus
    if st not in (RequestStatus.COMPLETED, RequestStatus.CLOSED, RequestStatus.CANCELED)
)


def is_staff(ctx: OrgContext) -> bool:
    return ctx.role in STAFF_ROLES


# --- properties -------------------------------------------------------------------------


def _visible_properties(ctx: OrgContext) -> Select[Property]:
    stmt = select(Property).where(Property.organization_id == ctx.org_id)
    if ctx.role is Role.CUSTOMER:
        stmt = stmt.where(
            Property.customer_membership_id == ctx.membership.id, Property.is_active.is_(True)
        )
    elif not is_staff(ctx):
        raise ApiError(403, "FORBIDDEN_ROLE", "Your role cannot browse properties")
    return stmt


def get_visible_property(db: Session, ctx: OrgContext, property_id: uuid.UUID) -> Property:
    prop = db.scalar(_visible_properties(ctx).where(Property.id == property_id))
    if prop is None:
        raise ApiError(404, "PROPERTY_NOT_FOUND", "Property not found")
    return prop


def _check_customer_membership(db: Session, ctx: OrgContext, membership_id: uuid.UUID) -> None:
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.organization_id == ctx.org_id,
        )
    )
    if membership is None:
        raise ApiError(404, "MEMBERSHIP_NOT_FOUND", "Customer membership not found")
    if membership.role != Role.CUSTOMER.value or not membership.is_active:
        raise ApiError(
            422, "NOT_A_CUSTOMER", "The membership must be an active member with role CUSTOMER"
        )


def list_properties(
    db: Session, ctx: OrgContext, page: PageParams, *, q: str | None, is_active: bool | None
) -> Page[s.PropertyOut]:
    stmt = _visible_properties(ctx)
    if q:
        pattern = f"%{escape_like(q)}%"
        stmt = stmt.where(
            Property.name.ilike(pattern, escape="\\") | Property.address.ilike(pattern, escape="\\")
        )
    if is_active is not None:
        stmt = stmt.where(Property.is_active.is_(is_active))
    total, paged = count_and_page(db, stmt.order_by(Property.name, Property.id), page)
    rows = db.scalars(paged).all()
    return Page(
        items=[s.PropertyOut.model_validate(r) for r in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


def create_property(db: Session, ctx: OrgContext, body: s.PropertyIn) -> s.PropertyOut:
    if body.customer_membership_id is not None:
        _check_customer_membership(db, ctx, body.customer_membership_id)
    prop = Property(organization_id=ctx.org_id, **body.model_dump())
    db.add(prop)
    db.flush()
    audit(
        db, ctx, "property.created", "property", prop.id, None, safe_snapshot(prop, PROPERTY_FIELDS)
    )
    db.commit()
    return s.PropertyOut.model_validate(prop)


def update_property(
    db: Session, ctx: OrgContext, property_id: uuid.UUID, body: s.PropertyPatch
) -> s.PropertyOut:
    prop = get_in_org(
        db, Property, property_id, ctx, lock=True, not_found_code="PROPERTY_NOT_FOUND"
    )
    changes = body.model_dump(exclude_unset=True)
    for key in ("name", "address", "access_instructions", "is_active"):
        if key in changes and changes[key] is None:
            raise ApiError(422, "VALIDATION_ERROR", f"{key} cannot be null")
    if changes.get("customer_membership_id") is not None:
        _check_customer_membership(db, ctx, changes["customer_membership_id"])
    before = safe_snapshot(prop, PROPERTY_FIELDS)
    for key, value in changes.items():
        setattr(prop, key, value)
    after = safe_snapshot(prop, PROPERTY_FIELDS)
    if after != before:
        audit(db, ctx, "property.updated", "property", prop.id, before, after)
    db.commit()
    return s.PropertyOut.model_validate(prop)


# --- assets ------------------------------------------------------------------------------


def _visible_assets(ctx: OrgContext) -> Select[Asset]:
    stmt = select(Asset).where(Asset.organization_id == ctx.org_id)
    if ctx.role is Role.CUSTOMER:
        own_properties = select(Property.id).where(
            Property.organization_id == ctx.org_id,
            Property.customer_membership_id == ctx.membership.id,
            Property.is_active.is_(True),
        )
        stmt = stmt.where(Asset.property_id.in_(own_properties))
    elif not is_staff(ctx):
        raise ApiError(403, "FORBIDDEN_ROLE", "Your role cannot browse assets")
    return stmt


def get_visible_asset(db: Session, ctx: OrgContext, asset_id: uuid.UUID) -> Asset:
    asset = db.scalar(_visible_assets(ctx).where(Asset.id == asset_id))
    if asset is None:
        raise ApiError(404, "ASSET_NOT_FOUND", "Asset not found")
    return asset


def add_asset_history(
    db: Session,
    *,
    organization_id: uuid.UUID,
    asset_id: uuid.UUID,
    event_type: str,
    summary: str,
    actor_user_id: uuid.UUID | None,
    request_id: uuid.UUID | None = None,
    occurred_at: datetime | None = None,
) -> None:
    db.add(
        AssetServiceHistory(
            organization_id=organization_id,
            asset_id=asset_id,
            request_id=request_id,
            event_type=event_type,
            summary=summary[:2000],
            actor_user_id=actor_user_id,
            occurred_at=occurred_at or utcnow(),
        )
    )


def list_assets(
    db: Session,
    ctx: OrgContext,
    page: PageParams,
    *,
    property_id: uuid.UUID | None,
    status: AssetStatus | None,
    q: str | None,
) -> Page[s.AssetOut]:
    stmt = _visible_assets(ctx)
    if property_id is not None:
        stmt = stmt.where(Asset.property_id == property_id)
    if status is not None:
        stmt = stmt.where(Asset.status == status.value)
    if q:
        pattern = f"%{escape_like(q)}%"
        stmt = stmt.where(
            Asset.code.ilike(pattern, escape="\\")
            | Asset.name.ilike(pattern, escape="\\")
            | Asset.serial_number.ilike(pattern, escape="\\")
        )
    total, paged = count_and_page(db, stmt.order_by(Asset.code, Asset.id), page)
    rows = db.scalars(paged).all()
    return Page(
        items=[s.AssetOut.model_validate(r) for r in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


def _code_taken() -> ApiError:
    return ApiError(409, "ASSET_CODE_TAKEN", "An asset with this code already exists")


def create_asset(db: Session, ctx: OrgContext, body: s.AssetIn) -> s.AssetOut:
    get_in_org(db, Property, body.property_id, ctx, not_found_code="PROPERTY_NOT_FOUND")
    if body.status is AssetStatus.RETIRED:
        raise ApiError(422, "ASSET_STATUS_INVALID", "A new asset cannot be RETIRED")
    asset = Asset(organization_id=ctx.org_id, **body.model_dump(mode="python"))
    asset.status = body.status.value
    db.add(asset)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise _code_taken() from exc
    add_asset_history(
        db,
        organization_id=ctx.org_id,
        asset_id=asset.id,
        event_type="ASSET_CREATED",
        summary=f"Asset {asset.code} created with status {asset.status}",
        actor_user_id=ctx.user_id,
    )
    audit(db, ctx, "asset.created", "asset", asset.id, None, safe_snapshot(asset, ASSET_FIELDS))
    db.commit()
    return s.AssetOut.model_validate(asset)


def update_asset(
    db: Session, ctx: OrgContext, asset_id: uuid.UUID, body: s.AssetPatch
) -> s.AssetOut:
    asset = get_in_org(db, Asset, asset_id, ctx, lock=True, not_found_code="ASSET_NOT_FOUND")
    changes = body.model_dump(exclude_unset=True)
    status_reason = changes.pop("status_reason", None)
    for key in ("code", "name", "asset_type", "notes", "status"):
        if key in changes and changes[key] is None:
            raise ApiError(422, "VALIDATION_ERROR", f"{key} cannot be null")
    new_status = changes.pop("status", None)
    if new_status is not None:
        new_status = AssetStatus(new_status).value
    old_status = asset.status
    if new_status is not None and new_status != old_status and old_status == AssetStatus.RETIRED:
        # Retirement is final: history stays, the asset never comes back (ASSET-04).
        raise ApiError(409, "ASSET_RETIRED", "A retired asset cannot change its status")

    before = safe_snapshot(asset, ASSET_FIELDS)
    for key, value in changes.items():
        setattr(asset, key, value)
    if new_status is not None:
        asset.status = new_status
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise _code_taken() from exc
    after = safe_snapshot(asset, ASSET_FIELDS)

    if new_status is not None and new_status != old_status:
        summary = f"Status {old_status} -> {new_status}"
        if status_reason:
            summary += f": {status_reason}"
        add_asset_history(
            db,
            organization_id=ctx.org_id,
            asset_id=asset.id,
            event_type="STATUS_CHANGED",
            summary=summary,
            actor_user_id=ctx.user_id,
        )
    edited = sorted(k for k in changes if before.get(k) != after.get(k))
    if edited:
        add_asset_history(
            db,
            organization_id=ctx.org_id,
            asset_id=asset.id,
            event_type="ASSET_UPDATED",
            summary="Changed: " + ", ".join(edited),
            actor_user_id=ctx.user_id,
        )
    if after != before:
        audit(db, ctx, "asset.updated", "asset", asset.id, before, after)
    db.commit()
    return s.AssetOut.model_validate(asset)


def _brief(r: ServiceRequest) -> s.RequestBrief:
    return s.RequestBrief(
        id=r.id,
        title=r.title,
        status=RequestStatus(r.status),
        priority=r.priority,
        created_at=r.created_at,
        completed_at=r.completed_at,
    )


def _org_today(ctx: OrgContext) -> date:
    return utcnow().astimezone(ZoneInfo(ctx.org.timezone)).date()


def get_asset_detail(db: Session, ctx: OrgContext, asset_id: uuid.UUID) -> s.AssetDetail:
    asset = get_visible_asset(db, ctx, asset_id)
    prop = db.get(Property, asset.property_id)
    if prop is None:  # composite FK guarantees it exists
        raise ApiError(404, "PROPERTY_NOT_FOUND", "Property not found")

    request_scope = select(ServiceRequest).where(
        ServiceRequest.organization_id == ctx.org_id, ServiceRequest.asset_id == asset.id
    )
    if ctx.role is Role.CUSTOMER:
        request_scope = request_scope.where(
            ServiceRequest.customer_membership_id == ctx.membership.id
        )
    open_requests = db.scalars(
        request_scope.where(ServiceRequest.status.in_(OPEN_STATUSES))
        .order_by(ServiceRequest.created_at.desc())
        .limit(50)
    ).all()
    last_completed = db.scalar(
        request_scope.where(
            ServiceRequest.completed_at.is_not(None),
            ServiceRequest.status.in_([RequestStatus.COMPLETED.value, RequestStatus.CLOSED.value]),
        )
        .order_by(ServiceRequest.completed_at.desc())
        .limit(1)
    )

    next_planned: s.NextPlanned | None = None
    if asset.status != AssetStatus.RETIRED:
        today = _org_today(ctx)
        plans = db.scalars(
            select(MaintenancePlan).where(
                MaintenancePlan.organization_id == ctx.org_id,
                MaintenancePlan.asset_id == asset.id,
                MaintenancePlan.is_active.is_(True),
            )
        ).all()
        candidates = [
            (next_occurrence(p.first_date, p.frequency, today), p.title, p.id) for p in plans
        ]
        if candidates:
            when, title, plan_id = min(candidates)
            next_planned = s.NextPlanned(plan_id=plan_id, title=title, date=when)

    base = s.AssetOut.model_validate(asset)
    return s.AssetDetail(
        **base.model_dump(),
        property=s.PropertyOut.model_validate(prop),
        open_requests=[_brief(r) for r in open_requests],
        last_completed=_brief(last_completed) if last_completed else None,
        next_planned=next_planned,
    )


def list_asset_history(
    db: Session, ctx: OrgContext, asset_id: uuid.UUID, page: PageParams
) -> Page[s.AssetHistoryEntry]:
    asset = get_visible_asset(db, ctx, asset_id)
    stmt = (
        select(AssetServiceHistory, ServiceRequest.title, User.full_name)
        .outerjoin(ServiceRequest, ServiceRequest.id == AssetServiceHistory.request_id)
        .outerjoin(User, User.id == AssetServiceHistory.actor_user_id)
        .where(
            AssetServiceHistory.organization_id == ctx.org_id,
            AssetServiceHistory.asset_id == asset.id,
        )
    )
    if ctx.role is Role.CUSTOMER:
        # A customer sees asset events and events of their own requests only.
        stmt = stmt.where(
            AssetServiceHistory.request_id.is_(None)
            | (ServiceRequest.customer_membership_id == ctx.membership.id)
        )
    total, paged = count_and_page(
        db,
        stmt.order_by(AssetServiceHistory.occurred_at.desc(), AssetServiceHistory.id),
        page,
    )
    items = [
        s.AssetHistoryEntry(
            id=h.id,
            occurred_at=h.occurred_at,
            event_type=h.event_type,
            summary=h.summary,
            request_id=h.request_id,
            request_title=title,
            actor_user_id=h.actor_user_id,
            actor_name=name,
        )
        for h, title, name in db.execute(paged).all()
    ]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)
