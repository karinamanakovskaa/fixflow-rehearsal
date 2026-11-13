"""Service requests: create (REQ-01/02, ASSET-03), list (REQ-04), details (REQ-05),
dispatcher triage (REQ-03). Status changes live in `services/lifecycle.py`.
"""

import hashlib
import json
import uuid

from sqlalchemy import Select, String, and_, case, cast, exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.domain import lifecycle
from app.models import (
    Asset,
    Assignment,
    OrganizationMembership,
    Property,
    RequestStatusHistory,
    ServiceCategory,
    ServiceRequest,
    TechnicianProfile,
    User,
    WorkNote,
)
from app.models.enums import AssetStatus, NoteVisibility, Priority, RequestStatus
from app.schemas import requests as s
from app.schemas.common import Page, PageParams
from app.services.assets import add_asset_history, get_visible_asset, get_visible_property
from app.services.common import audit, count_and_page, escape_like, get_in_org
from app.services.lifecycle import allowed_actions
from app.services.request_access import active_assignment, get_visible_request, visible_requests
from app.services.timeline import build_timeline

MAX_DUPLICATE_CHAIN = 100


# --- categories --------------------------------------------------------------------------


def list_active_categories(
    db: Session, ctx: OrgContext, page: PageParams
) -> Page[s.CategoryPublic]:
    stmt = (
        select(ServiceCategory)
        .where(ServiceCategory.organization_id == ctx.org_id, ServiceCategory.is_active.is_(True))
        .order_by(ServiceCategory.name)
    )
    total, paged = count_and_page(db, stmt, page)
    return Page(
        items=[s.CategoryPublic.model_validate(c) for c in db.scalars(paged).all()],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


def _active_category(db: Session, ctx: OrgContext, category_id: uuid.UUID) -> ServiceCategory:
    category = get_in_org(
        db, ServiceCategory, category_id, ctx, not_found_code="CATEGORY_NOT_FOUND"
    )
    if not category.is_active:
        raise ApiError(422, "CATEGORY_INACTIVE", "This category is no longer offered")
    return category


# --- create ------------------------------------------------------------------------------


def create_request(db: Session, ctx: OrgContext, body: s.RequestCreate) -> ServiceRequest:
    # Only the customer's own property (and assets on it); anything else is 404 (ASSET-03).
    prop = get_visible_property(db, ctx, body.property_id)
    if body.asset_id is not None:
        asset = get_visible_asset(db, ctx, body.asset_id)
        if asset.property_id != prop.id:
            raise ApiError(404, "ASSET_NOT_FOUND", "Asset not found on this property")
        if asset.status == AssetStatus.RETIRED:
            raise ApiError(409, "ASSET_RETIRED", "A retired asset cannot get new requests")
    _active_category(db, ctx, body.category_id)

    req = ServiceRequest(
        organization_id=ctx.org_id,
        title=body.title,
        description=body.description,
        category_id=body.category_id,
        property_id=prop.id,
        asset_id=body.asset_id,
        priority=body.priority.value,
        status=RequestStatus.SUBMITTED.value,
        customer_membership_id=ctx.membership.id,
        created_by_user_id=ctx.user_id,
        preferred_start_at=body.preferred_start_at,
        preferred_end_at=body.preferred_end_at,
    )
    db.add(req)
    db.flush()
    db.add(
        RequestStatusHistory(
            organization_id=ctx.org_id,
            request_id=req.id,
            from_status=None,
            to_status=RequestStatus.SUBMITTED.value,
            actor_user_id=ctx.user_id,
        )
    )
    audit(
        db,
        ctx,
        "request.created",
        "service_request",
        req.id,
        None,
        {
            "title": req.title,
            "category_id": req.category_id,
            "property_id": req.property_id,
            "asset_id": req.asset_id,
            "priority": req.priority,
            "status": req.status,
        },
    )
    if req.asset_id is not None:
        add_asset_history(
            db,
            organization_id=ctx.org_id,
            asset_id=req.asset_id,
            request_id=req.id,
            event_type="REQUEST_SUBMITTED",
            summary=req.title,
            actor_user_id=ctx.user_id,
        )
    db.commit()
    return req


# --- list --------------------------------------------------------------------------------

_PRIORITY_RANK = case(
    (ServiceRequest.priority == Priority.HIGH.value, 3),
    (ServiceRequest.priority == Priority.NORMAL.value, 2),
    else_=1,
)


def _apply_sort(stmt: Select[ServiceRequest], sort: s.RequestSort) -> Select[ServiceRequest]:
    descending = sort.startswith("-")
    key = sort.lstrip("-")
    column = {
        "created_at": ServiceRequest.created_at,
        "updated_at": ServiceRequest.updated_at,
        "priority": _PRIORITY_RANK,
    }[key]
    primary = column.desc() if descending else column.asc()
    # Stable order for pagination: newest first as tie-breaker, then id.
    return stmt.order_by(primary, ServiceRequest.created_at.desc(), ServiceRequest.id)


def _technician_names(db: Session, request_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Name of the technician on the active assignment of each request (one query)."""
    if not request_ids:
        return {}
    rows = db.execute(
        select(Assignment.request_id, User.full_name)
        .join(TechnicianProfile, TechnicianProfile.id == Assignment.technician_id)
        .join(OrganizationMembership, OrganizationMembership.id == TechnicianProfile.membership_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(Assignment.request_id.in_(request_ids), Assignment.is_active.is_(True))
    ).all()
    return {rid: name for rid, name in rows}


def _asset_ref(asset: Asset | None) -> s.AssetRef | None:
    if asset is None:
        return None
    return s.AssetRef(
        id=asset.id,
        code=asset.code,
        name=asset.name,
        asset_type=asset.asset_type,
        status=AssetStatus(asset.status),
    )


def list_requests(
    db: Session,
    ctx: OrgContext,
    page: PageParams,
    *,
    q: str | None,
    statuses: list[RequestStatus] | None,
    priority: Priority | None,
    category_id: uuid.UUID | None,
    property_id: uuid.UUID | None,
    asset_id: uuid.UUID | None,
    technician_id: uuid.UUID | None,
    sort: s.RequestSort,
) -> Page[s.RequestListItem]:
    stmt = visible_requests(db, ctx).join(
        Property,
        and_(
            Property.id == ServiceRequest.property_id,
            Property.organization_id == ServiceRequest.organization_id,
        ),
    )
    if q:
        text = q.strip()
        pattern = f"%{escape_like(text)}%"
        conditions = [
            ServiceRequest.title.ilike(pattern, escape="\\"),
            Property.address.ilike(pattern, escape="\\"),
            Property.name.ilike(pattern, escape="\\"),
        ]
        try:
            conditions.append(ServiceRequest.id == uuid.UUID(text))
        except ValueError:
            # Short id as shown in the UI: the first hex characters of the UUID.
            if len(text) >= 4 and all(ch in "0123456789abcdefABCDEF-" for ch in text):
                conditions.append(
                    cast(ServiceRequest.id, String).ilike(
                        f"{escape_like(text.lower())}%", escape="\\"
                    )
                )
        clause = conditions[0]
        for extra in conditions[1:]:
            clause = clause | extra
        stmt = stmt.where(clause)
    if statuses:
        stmt = stmt.where(ServiceRequest.status.in_([st.value for st in statuses]))
    if priority is not None:
        stmt = stmt.where(ServiceRequest.priority == priority.value)
    if category_id is not None:
        stmt = stmt.where(ServiceRequest.category_id == category_id)
    if property_id is not None:
        stmt = stmt.where(ServiceRequest.property_id == property_id)
    if asset_id is not None:
        stmt = stmt.where(ServiceRequest.asset_id == asset_id)
    if technician_id is not None:
        stmt = stmt.where(
            exists().where(
                Assignment.request_id == ServiceRequest.id,
                Assignment.technician_id == technician_id,
                Assignment.is_active.is_(True),
            )
        )

    total, paged = count_and_page(db, _apply_sort(stmt, sort), page)
    rows = db.scalars(paged).all()
    ids = [r.id for r in rows]

    categories = {
        c.id: c
        for c in db.scalars(
            select(ServiceCategory).where(ServiceCategory.id.in_({r.category_id for r in rows}))
        ).all()
    }
    properties = {
        p.id: p
        for p in db.scalars(select(Property).where(Property.id.in_({r.property_id for r in rows})))
    }
    asset_ids = {r.asset_id for r in rows if r.asset_id is not None}
    assets = (
        {a.id: a for a in db.scalars(select(Asset).where(Asset.id.in_(asset_ids))).all()}
        if asset_ids
        else {}
    )
    tech_names = _technician_names(db, ids)

    items = []
    for r in rows:
        cat = categories[r.category_id]
        prop = properties[r.property_id]
        items.append(
            s.RequestListItem(
                id=r.id,
                title=r.title,
                status=RequestStatus(r.status),
                priority=Priority(r.priority),
                category=s.Ref(id=cat.id, name=cat.name),
                property=s.PropertyRef(id=prop.id, name=prop.name, address=prop.address),
                asset=_asset_ref(assets.get(r.asset_id)) if r.asset_id else None,
                technician_name=tech_names.get(r.id),
                duplicate_of_id=r.duplicate_of_id,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


# --- details -----------------------------------------------------------------------------


def _assignment_ref(db: Session, assignment: Assignment | None) -> s.AssignmentRef | None:
    if assignment is None:
        return None
    name = db.scalar(
        select(User.full_name)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .join(TechnicianProfile, TechnicianProfile.membership_id == OrganizationMembership.id)
        .where(TechnicianProfile.id == assignment.technician_id)
    )
    return s.AssignmentRef(
        id=assignment.id,
        technician_id=assignment.technician_id,
        technician_name=name or "",
        start_at=assignment.start_at,
        end_at=assignment.end_at,
        status=assignment.status,
    )


def request_detail(db: Session, ctx: OrgContext, req: ServiceRequest) -> s.RequestDetail:
    category = db.get(ServiceCategory, req.category_id)
    prop = db.get(Property, req.property_id)
    asset = db.get(Asset, req.asset_id) if req.asset_id else None
    author = db.get(User, req.created_by_user_id) if req.created_by_user_id else None
    duplicate = (
        db.scalar(
            select(ServiceRequest).where(
                ServiceRequest.id == req.duplicate_of_id,
                ServiceRequest.organization_id == ctx.org_id,
            )
        )
        if req.duplicate_of_id
        else None
    )
    if category is None or prop is None:  # composite FKs guarantee both exist
        raise ApiError(404, "REQUEST_NOT_FOUND", "Service request not found")
    assignment = active_assignment(db, req)
    return s.RequestDetail(
        id=req.id,
        organization=s.Ref(id=ctx.org.id, name=ctx.org.name),
        author=s.Ref(id=author.id, name=author.full_name) if author else None,
        customer_membership_id=req.customer_membership_id,
        title=req.title,
        description=req.description,
        status=RequestStatus(req.status),
        priority=Priority(req.priority),
        category=s.Ref(id=category.id, name=category.name),
        property=s.PropertyDetailRef(
            id=prop.id,
            name=prop.name,
            address=prop.address,
            access_instructions=prop.access_instructions,
        ),
        asset=_asset_ref(asset),
        preferred_start_at=req.preferred_start_at,
        preferred_end_at=req.preferred_end_at,
        # The original request's title is shown only if the caller may see that request.
        duplicate_of=(
            s.Ref(id=duplicate.id, name=duplicate.title)
            if duplicate is not None and _can_see(db, ctx, duplicate.id)
            else None
        ),
        current_assignment=_assignment_ref(db, assignment),
        completed_at=req.completed_at,
        closed_at=req.closed_at,
        created_at=req.created_at,
        updated_at=req.updated_at,
        allowed_actions=allowed_actions(db, ctx, req, assignment),
        timeline=build_timeline(db, ctx, req),
    )


def _can_see(db: Session, ctx: OrgContext, request_id: uuid.UUID) -> bool:
    return (
        db.scalar(visible_requests(db, ctx).where(ServiceRequest.id == request_id).limit(1))
        is not None
    )


def get_request_detail(db: Session, ctx: OrgContext, request_id: uuid.UUID) -> s.RequestDetail:
    return request_detail(db, ctx, get_visible_request(db, ctx, request_id))


# --- dispatcher triage (REQ-03) -----------------------------------------------------------


def _lock_open_request(db: Session, ctx: OrgContext, request_id: uuid.UUID) -> ServiceRequest:
    req = get_visible_request(db, ctx, request_id, lock=True)
    if lifecycle.is_final(req.status):
        raise ApiError(409, "REQUEST_FINAL", f"A {req.status} request can no longer be changed")
    return req


def triage(db: Session, ctx: OrgContext, request_id: uuid.UUID, body: s.TriageIn) -> ServiceRequest:
    req = _lock_open_request(db, ctx, request_id)
    before = {"category_id": req.category_id, "priority": req.priority}
    if body.category_id is not None and body.category_id != req.category_id:
        _active_category(db, ctx, body.category_id)
        req.category_id = body.category_id
    if body.priority is not None:
        req.priority = body.priority.value
    after = {"category_id": req.category_id, "priority": req.priority}
    if after == before:
        raise ApiError(422, "NO_CHANGES", "Category and priority are already set to these values")
    audit(
        db,
        ctx,
        "request.triage_updated",
        "service_request",
        req.id,
        before,
        {**after, "reason": body.reason},
    )
    db.commit()
    return req


def mark_duplicate(
    db: Session, ctx: OrgContext, request_id: uuid.UUID, body: s.DuplicateIn
) -> ServiceRequest:
    req = _lock_open_request(db, ctx, request_id)
    if body.duplicate_of_id == req.id:
        raise ApiError(422, "DUPLICATE_OF_SELF", "A request cannot duplicate itself")
    original = get_in_org(
        db, ServiceRequest, body.duplicate_of_id, ctx, not_found_code="REQUEST_NOT_FOUND"
    )
    # Walk the chain of the original: linking must not create a cycle.
    cursor: ServiceRequest | None = original
    for _ in range(MAX_DUPLICATE_CHAIN):
        if cursor is None or cursor.duplicate_of_id is None:
            break
        if cursor.duplicate_of_id == req.id:
            raise ApiError(409, "DUPLICATE_CYCLE", "This link would create a duplicate cycle")
        cursor = db.get(ServiceRequest, cursor.duplicate_of_id)
    before = {"duplicate_of_id": req.duplicate_of_id}
    req.duplicate_of_id = original.id
    audit(
        db,
        ctx,
        "request.duplicate_marked",
        "service_request",
        req.id,
        before,
        {"duplicate_of_id": original.id, "reason": body.reason},
    )
    db.commit()
    return req


def _note_out(note: WorkNote) -> s.NoteOut:
    return s.NoteOut(
        id=note.id,
        request_id=note.request_id,
        kind=note.kind,
        visibility=NoteVisibility(note.visibility),
        body=note.body,
        author_user_id=note.author_user_id,
        created_at=note.created_at,
    )


def _payload_hash(payload: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def add_triage_note(
    db: Session, ctx: OrgContext, request_id: uuid.UUID, body: s.TriageNoteIn
) -> s.NoteOut:
    """Internal triage note. Idempotent by `client_command_id` (API-03):
    same id + same content -> the original note; same id + other content -> 409."""
    req = get_visible_request(db, ctx, request_id)
    payload_hash = _payload_hash(
        {"request_id": str(req.id), "kind": "TRIAGE", "body": body.body, "author": str(ctx.user_id)}
    )

    def replay() -> s.NoteOut | None:
        existing = db.scalar(
            select(WorkNote).where(
                WorkNote.organization_id == ctx.org_id,
                WorkNote.client_command_id == body.client_command_id,
            )
        )
        if existing is None:
            return None
        if existing.payload_hash != payload_hash:
            raise ApiError(
                409,
                "IDEMPOTENCY_KEY_REUSED",
                "This client_command_id was already used for a different note",
            )
        return _note_out(existing)

    if (previous := replay()) is not None:
        return previous
    if lifecycle.is_final(req.status):
        raise ApiError(409, "REQUEST_FINAL", f"A {req.status} request can no longer be changed")

    note = WorkNote(
        organization_id=ctx.org_id,
        request_id=req.id,
        author_user_id=ctx.user_id,
        visibility=NoteVisibility.INTERNAL.value,
        kind="TRIAGE",
        body=body.body,
        client_command_id=body.client_command_id,
        payload_hash=payload_hash,
    )
    db.add(note)
    try:
        db.commit()
    except IntegrityError as exc:
        # A concurrent retry with the same id won the insert: answer like a replay.
        db.rollback()
        previous = replay()
        if previous is None:
            raise ApiError(409, "CONFLICT", "The note could not be saved") from exc
        return previous
    return _note_out(note)
