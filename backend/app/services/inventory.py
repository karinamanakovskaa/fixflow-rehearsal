"""Inventory: items, restocks, material write-off (INV-01..06).

Stock changes are single SQL statements that check and change the row at once:

- restock:   UPDATE ... SET on_hand = on_hand + :q ... RETURNING on_hand
- write-off: UPDATE ... SET on_hand = on_hand - :q WHERE ... AND on_hand >= :q RETURNING ...

PostgreSQL locks the row for the UPDATE; a concurrent write-off waits, then re-checks
`on_hand >= :q` against the committed value. So two technicians taking the last units
can never both succeed, and `CHECK (on_hand >= 0)` is the last line of defence (INV-04).
The usage row, the stock change and the audit event commit together or not at all.
A write-off is idempotent by `client_command_id` (INV-05, `services/idempotency.py`).
"""

import uuid

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.domain import money
from app.models import InventoryItem, InventoryRestock, MaterialUsage, User
from app.models.enums import RequestStatus, Role
from app.schemas import inventory as s
from app.schemas.common import Page, PageParams
from app.services import events, idempotency, notifications
from app.services.audit import safe_snapshot
from app.services.common import audit, count_and_page, escape_like, get_in_org
from app.services.request_access import (
    active_assignment,
    get_visible_request,
    technician_profile_id,
)

ITEM_FIELDS = (
    "code",
    "name",
    "unit",
    "on_hand",
    "reorder_threshold",
    "unit_price_tyiyn",
    "is_active",
)
MAX_ON_HAND = 2_147_483_647  # INTEGER column
USAGE_SCOPE = "material.use"


def item_out(item: InventoryItem) -> s.ItemOut:
    return s.ItemOut(
        id=item.id,
        code=item.code,
        name=item.name,
        unit=item.unit,
        on_hand=item.on_hand,
        reorder_threshold=item.reorder_threshold,
        is_low_stock=item.on_hand <= item.reorder_threshold,
        unit_price_tyiyn=item.unit_price_tyiyn,
        unit_price_display=money.format_kgs(item.unit_price_tyiyn),
        is_active=item.is_active,
        updated_at=item.updated_at,
    )


def _get_item(
    db: Session, ctx: OrgContext, item_id: uuid.UUID, *, lock: bool = False
) -> InventoryItem:
    item = get_in_org(
        db, InventoryItem, item_id, ctx, lock=lock, not_found_code="INVENTORY_ITEM_NOT_FOUND"
    )
    if not item.is_active and ctx.role is Role.TECHNICIAN:
        raise ApiError(404, "INVENTORY_ITEM_NOT_FOUND", "Inventory item not found")
    return item


# --- items ------------------------------------------------------------------------------------


def list_items(
    db: Session,
    ctx: OrgContext,
    page: PageParams,
    *,
    low_stock: bool,
    q: str | None,
    include_inactive: bool,
) -> Page[s.ItemOut]:
    """Items of the caller's org (INV-01/06). `low_stock`: on hand <= reorder threshold."""
    stmt = select(InventoryItem).where(InventoryItem.organization_id == ctx.org_id)
    if not include_inactive or ctx.role is Role.TECHNICIAN:
        stmt = stmt.where(InventoryItem.is_active.is_(True))
    if low_stock:
        stmt = stmt.where(InventoryItem.on_hand <= InventoryItem.reorder_threshold)
    if q:
        pattern = f"%{escape_like(q)}%"
        stmt = stmt.where(
            or_(
                InventoryItem.code.ilike(pattern, escape="\\"),
                InventoryItem.name.ilike(pattern, escape="\\"),
            )
        )
    total, stmt = count_and_page(db, stmt.order_by(InventoryItem.code), page)
    items = [item_out(i) for i in db.scalars(stmt).all()]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


def get_item(db: Session, ctx: OrgContext, item_id: uuid.UUID) -> s.ItemOut:
    return item_out(_get_item(db, ctx, item_id))


def create_item(db: Session, ctx: OrgContext, body: s.ItemCreate) -> s.ItemOut:
    item = InventoryItem(
        organization_id=ctx.org_id,
        code=body.code,
        name=body.name,
        unit=body.unit,
        on_hand=body.initial_quantity,
        reorder_threshold=body.reorder_threshold,
        unit_price_tyiyn=body.unit_price_tyiyn,
    )
    db.add(item)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "ITEM_CODE_TAKEN", "An item with this code already exists", {"code": body.code}
        ) from exc
    if body.initial_quantity > 0:
        db.add(
            InventoryRestock(
                organization_id=ctx.org_id,
                item_id=item.id,
                quantity=body.initial_quantity,
                reason="Initial stock",
                created_by_user_id=ctx.user_id,
            )
        )
    audit(
        db,
        ctx,
        "inventory.item_created",
        "inventory_item",
        item.id,
        None,
        safe_snapshot(item, ITEM_FIELDS),
    )
    db.commit()
    return item_out(item)


def update_item(db: Session, ctx: OrgContext, item_id: uuid.UUID, body: s.ItemUpdate) -> s.ItemOut:
    item = _get_item(db, ctx, item_id, lock=True)
    before = safe_snapshot(item, ITEM_FIELDS)
    for name in body.model_fields_set:
        setattr(item, name, getattr(body, name))
    db.flush()
    audit(
        db,
        ctx,
        "inventory.item_updated",
        "inventory_item",
        item.id,
        before,
        safe_snapshot(item, ITEM_FIELDS),
    )
    db.commit()
    db.refresh(item)
    return item_out(item)


# --- restocks ---------------------------------------------------------------------------------


def _names(db: Session, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not user_ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(user_ids))).all())


def restock(db: Session, ctx: OrgContext, item_id: uuid.UUID, body: s.RestockIn) -> s.RestockOut:
    """INV-02: add stock with a reason; quantity, author and time are recorded."""
    _get_item(db, ctx, item_id)
    on_hand = db.scalar(
        update(InventoryItem)
        .where(
            InventoryItem.id == item_id,
            InventoryItem.organization_id == ctx.org_id,
            InventoryItem.on_hand <= MAX_ON_HAND - body.quantity,
        )
        .values(on_hand=InventoryItem.on_hand + body.quantity)
        .returning(InventoryItem.on_hand)
    )
    if on_hand is None:
        db.rollback()
        raise ApiError(409, "STOCK_LIMIT", "The stock level would exceed the maximum")
    row = InventoryRestock(
        organization_id=ctx.org_id,
        item_id=item_id,
        quantity=body.quantity,
        reason=body.reason,
        created_by_user_id=ctx.user_id,
    )
    db.add(row)
    db.flush()
    audit(
        db,
        ctx,
        "inventory.restocked",
        "inventory_item",
        item_id,
        {"on_hand": on_hand - body.quantity},
        {"on_hand": on_hand, "quantity": body.quantity, "reason": body.reason},
    )
    db.commit()
    return s.RestockOut(
        id=row.id,
        item_id=item_id,
        quantity=row.quantity,
        reason=row.reason,
        created_by_user_id=ctx.user_id,
        created_by_name=ctx.user.full_name,
        created_at=row.created_at,
        on_hand_after=on_hand,
    )


def list_restocks(
    db: Session, ctx: OrgContext, item_id: uuid.UUID, page: PageParams
) -> Page[s.RestockOut]:
    _get_item(db, ctx, item_id)
    stmt = (
        select(InventoryRestock)
        .where(InventoryRestock.organization_id == ctx.org_id, InventoryRestock.item_id == item_id)
        .order_by(InventoryRestock.created_at.desc(), InventoryRestock.id)
    )
    total, stmt = count_and_page(db, stmt, page)
    rows = db.scalars(stmt).all()
    names = _names(db, {r.created_by_user_id for r in rows})
    items = [
        s.RestockOut(
            id=r.id,
            item_id=r.item_id,
            quantity=r.quantity,
            reason=r.reason,
            created_by_user_id=r.created_by_user_id,
            created_by_name=names.get(r.created_by_user_id),
            created_at=r.created_at,
        )
        for r in rows
    ]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


# --- material usage -------------------------------------------------------------------------


def _usage_out(
    usage: MaterialUsage, item: InventoryItem, author: str | None, on_hand_after: int | None
) -> s.MaterialUsageOut:
    return s.MaterialUsageOut(
        id=usage.id,
        request_id=usage.request_id,
        item_id=usage.item_id,
        item_code=item.code,
        item_name=item.name,
        unit=item.unit,
        technician_id=usage.technician_id,
        quantity=usage.quantity,
        unit_price_tyiyn=usage.unit_price_tyiyn,
        total_tyiyn=usage.total_tyiyn,
        unit_price_display=money.format_kgs(usage.unit_price_tyiyn),
        total_display=money.format_kgs(usage.total_tyiyn),
        created_by_name=author,
        created_at=usage.created_at,
        on_hand_after=on_hand_after,
    )


def use_material(
    db: Session, ctx: OrgContext, request_id: uuid.UUID, body: s.MaterialUseIn
) -> s.MaterialUsageOut:
    """INV-03/04/05: the assigned technician writes off stock to an IN_PROGRESS request."""
    payload = {"request_id": request_id, "item_id": body.item_id, "quantity": body.quantity}

    def execute() -> s.MaterialUsageOut:
        # Lock the request: a write-off and a status change of one request never overlap.
        req = get_visible_request(db, ctx, request_id, lock=True)
        if req.status != RequestStatus.IN_PROGRESS:
            raise ApiError(
                409,
                "REQUEST_NOT_IN_PROGRESS",
                "Materials can be written off only while work is in progress",
                {"status": req.status},
            )
        tech_id = technician_profile_id(db, ctx)
        assignment = active_assignment(db, req)
        if tech_id is None or assignment is None or assignment.technician_id != tech_id:
            raise ApiError(
                403,
                "NOT_ASSIGNED_TECHNICIAN",
                "Only the technician assigned to this request can do this",
            )
        item = _get_item(db, ctx, body.item_id)
        if not item.is_active:
            raise ApiError(404, "INVENTORY_ITEM_NOT_FOUND", "Inventory item not found")

        taken = db.execute(
            update(InventoryItem)
            .where(
                InventoryItem.id == item.id,
                InventoryItem.organization_id == ctx.org_id,
                InventoryItem.is_active.is_(True),
                InventoryItem.on_hand >= body.quantity,
            )
            .values(on_hand=InventoryItem.on_hand - body.quantity)
            .returning(InventoryItem.on_hand, InventoryItem.unit_price_tyiyn)
        ).first()
        if taken is None:
            db.rollback()
            current = db.scalar(select(InventoryItem.on_hand).where(InventoryItem.id == item.id))
            raise ApiError(
                409,
                "INSUFFICIENT_STOCK",
                "Not enough stock for this write-off; nothing was changed",
                {"requested": body.quantity, "on_hand": current},
            )
        on_hand_after, unit_price = taken
        usage = MaterialUsage(
            organization_id=ctx.org_id,
            request_id=req.id,
            item_id=item.id,
            technician_id=tech_id,
            quantity=body.quantity,
            unit_price_tyiyn=unit_price,  # snapshot: later price changes do not apply
            total_tyiyn=money.line_total(body.quantity, unit_price),
            client_command_id=body.client_command_id,
            payload_hash=idempotency.payload_hash(payload),
            created_by_user_id=ctx.user_id,
        )
        db.add(usage)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise idempotency.key_reused_error(USAGE_SCOPE) from exc
        audit(
            db,
            ctx,
            "material.used",
            "material_usage",
            usage.id,
            {"on_hand": on_hand_after + body.quantity},
            {
                "request_id": req.id,
                "item_id": item.id,
                "quantity": body.quantity,
                "unit_price_tyiyn": unit_price,
                "total_tyiyn": usage.total_tyiyn,
                "on_hand": on_hand_after,
            },
        )
        # INV-06: tell the admins once, when this write-off crosses the reorder threshold.
        if on_hand_after + body.quantity > item.reorder_threshold >= on_hand_after:
            notifications.low_stock(db, ctx, item, on_hand_after)
        events.request_changed(db, req, "material.used")
        return _usage_out(usage, item, ctx.user.full_name, on_hand_after)

    return idempotency.run(
        db,
        ctx,
        scope=USAGE_SCOPE,
        key=body.client_command_id,
        payload=payload,
        execute=execute,
        out_model=s.MaterialUsageOut,
        status_code=201,
    )


def list_usages(
    db: Session, ctx: OrgContext, request_id: uuid.UUID, page: PageParams
) -> Page[s.MaterialUsageOut]:
    req = get_visible_request(db, ctx, request_id)
    stmt = (
        select(MaterialUsage, InventoryItem)
        .join(InventoryItem, InventoryItem.id == MaterialUsage.item_id)
        .where(MaterialUsage.organization_id == ctx.org_id, MaterialUsage.request_id == req.id)
        .order_by(MaterialUsage.created_at, MaterialUsage.id)
    )
    total, stmt = count_and_page(db, stmt, page)
    rows = db.execute(stmt).all()
    names = _names(db, {u.created_by_user_id for u, _ in rows})
    items = [_usage_out(u, i, names.get(u.created_by_user_id), None) for u, i in rows]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)
