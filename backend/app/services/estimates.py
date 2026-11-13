"""Estimates: versions, submission, customer decisions, the work-start gate (EST-01..06).

Lifecycle of one version:  DRAFT -> AWAITING_APPROVAL -> APPROVED | REJECTED
                           any of DRAFT / AWAITING_APPROVAL / REJECTED -> SUPERSEDED (withdraw)
                           APPROVED / AWAITING_APPROVAL / REJECTED -> SUPERSEDED (newer version
                           submitted)

- Only a DRAFT can be edited. Once submitted, the content never changes (EST-02); a
  correction is a new version that supersedes the previous one when it is submitted.
  The database enforces this too (trigger `estimates_guard_sent`, migration 0005).
- A request has at most one DRAFT and at most one "current sent" version
  (AWAITING_APPROVAL / APPROVED / REJECTED): partial unique indexes, migration 0005.
- Commands that change versions lock the request row first (`SELECT ... FOR UPDATE`), so
  "create version", "submit" and "start work" of one request run one after another.
- A customer decision is a conditional `UPDATE ... WHERE status = 'AWAITING_APPROVAL'`:
  of two concurrent decisions exactly one changes a row, the other gets 409 (EST-03).
- Work start (ACCEPTED -> IN_PROGRESS) is refused while the current sent version is not
  APPROVED (EST-04). An approval belongs to its version only (EST-06).
"""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.domain import money
from app.models import Estimate, EstimateLine, InventoryItem, ServiceRequest, User
from app.models.enums import EstimateStatus, RequestStatus, Role
from app.schemas import estimates as s
from app.schemas.common import Page, PageParams
from app.services import events, idempotency, notifications, sla
from app.services.common import audit, count_and_page, utcnow
from app.services.request_access import get_visible_request

SENT_STATUSES = (
    EstimateStatus.AWAITING_APPROVAL.value,
    EstimateStatus.APPROVED.value,
    EstimateStatus.REJECTED.value,
)
WITHDRAWABLE_STATUSES = (
    EstimateStatus.DRAFT.value,
    EstimateStatus.AWAITING_APPROVAL.value,
    EstimateStatus.REJECTED.value,
)
# A request in these statuses gets no new or re-submitted estimate versions.
CLOSED_FOR_ESTIMATES = (RequestStatus.COMPLETED, RequestStatus.CLOSED, RequestStatus.CANCELED)
STAFF = (Role.DISPATCHER, Role.ADMIN)


# --- reading --------------------------------------------------------------------------------


def _sees_drafts(ctx: OrgContext) -> bool:
    return ctx.role in STAFF


def estimate_out(db: Session, est: Estimate) -> s.EstimateOut:
    lines = db.scalars(
        select(EstimateLine)
        .where(
            EstimateLine.organization_id == est.organization_id,
            EstimateLine.estimate_id == est.id,
        )
        .order_by(EstimateLine.created_at, EstimateLine.id)
    ).all()
    user_ids = {u for u in (est.created_by_user_id, est.decided_by_user_id) if u is not None}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(user_ids))).all())
    return s.EstimateOut(
        id=est.id,
        request_id=est.request_id,
        version=est.version,
        status=EstimateStatus(est.status),
        supersedes_id=est.supersedes_id,
        labor_minutes=est.labor_minutes,
        labor_rate_tyiyn_per_hour=est.labor_rate_tyiyn_per_hour,
        labor_total_tyiyn=est.labor_total_tyiyn,
        materials_total_tyiyn=est.materials_total_tyiyn,
        total_tyiyn=est.total_tyiyn,
        labor_rate_display=money.format_kgs(est.labor_rate_tyiyn_per_hour),
        labor_total_display=money.format_kgs(est.labor_total_tyiyn),
        materials_total_display=money.format_kgs(est.materials_total_tyiyn),
        total_display=money.format_kgs(est.total_tyiyn),
        lines=[
            s.EstimateLineOut(
                id=line.id,
                inventory_item_id=line.inventory_item_id,
                description=line.description,
                quantity=line.quantity,
                unit_price_tyiyn=line.unit_price_tyiyn,
                line_total_tyiyn=line.line_total_tyiyn,
                unit_price_display=money.format_kgs(line.unit_price_tyiyn),
                line_total_display=money.format_kgs(line.line_total_tyiyn),
            )
            for line in lines
        ],
        created_by_name=names.get(est.created_by_user_id),
        created_at=est.created_at,
        submitted_at=est.submitted_at,
        decided_by_user_id=est.decided_by_user_id,
        decided_by_name=names.get(est.decided_by_user_id) if est.decided_by_user_id else None,
        decided_at=est.decided_at,
        rejection_reason=est.rejection_reason,
    )


def _get_estimate(
    db: Session, ctx: OrgContext, estimate_id: uuid.UUID, *, lock_request: bool = False
) -> tuple[Estimate, ServiceRequest]:
    """The estimate and its request, if the caller may see them; otherwise 404.

    Customers and technicians never see drafts. With `lock_request=True` the request row
    is locked first and the estimate is re-read after the lock.
    """
    est = db.scalar(
        select(Estimate).where(Estimate.id == estimate_id, Estimate.organization_id == ctx.org_id)
    )
    if est is None:
        raise ApiError(404, "ESTIMATE_NOT_FOUND", "Estimate not found")
    req = get_visible_request(db, ctx, est.request_id, lock=lock_request)
    if lock_request:
        est = db.scalar(
            select(Estimate)
            .where(Estimate.id == estimate_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        assert est is not None  # noqa: S101 - estimates are never deleted once seen
    if est.status == EstimateStatus.DRAFT and not _sees_drafts(ctx):
        raise ApiError(404, "ESTIMATE_NOT_FOUND", "Estimate not found")
    return est, req


def get_estimate(db: Session, ctx: OrgContext, estimate_id: uuid.UUID) -> s.EstimateOut:
    est, _ = _get_estimate(db, ctx, estimate_id)
    return estimate_out(db, est)


def list_estimates(
    db: Session, ctx: OrgContext, request_id: uuid.UUID, page: PageParams
) -> Page[s.EstimateOut]:
    """All versions of a request, newest first (EST-06: the version history)."""
    req = get_visible_request(db, ctx, request_id)
    stmt = select(Estimate).where(
        Estimate.organization_id == ctx.org_id, Estimate.request_id == req.id
    )
    if not _sees_drafts(ctx):
        stmt = stmt.where(Estimate.status != EstimateStatus.DRAFT.value)
    total, stmt = count_and_page(db, stmt.order_by(Estimate.version.desc()), page)
    items = [estimate_out(db, e) for e in db.scalars(stmt).all()]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


def current_sent_estimate(db: Session, req: ServiceRequest) -> Estimate | None:
    """The version the customer has to decide on / has decided on (at most one)."""
    return db.scalar(
        select(Estimate).where(
            Estimate.organization_id == req.organization_id,
            Estimate.request_id == req.id,
            Estimate.status.in_(SENT_STATUSES),
        )
    )


def start_blocked_by_estimate(db: Session, req: ServiceRequest) -> ApiError | None:
    """EST-04: why work on `req` may not start yet, or None.

    No estimate, only a draft, or only withdrawn/superseded versions -> work may start.
    A sent version that is not APPROVED (waiting or rejected) -> 409.
    """
    current = current_sent_estimate(db, req)
    if current is None or current.status == EstimateStatus.APPROVED:
        return None
    return ApiError(
        409,
        "ESTIMATE_NOT_APPROVED",
        "Work cannot start before the customer approves the estimate",
        {"estimate_id": str(current.id), "version": current.version, "status": current.status},
    )


# --- staff commands -------------------------------------------------------------------------


def _lines_with_totals(
    db: Session, ctx: OrgContext, body: s.EstimateIn
) -> tuple[int, int, list[tuple[s.EstimateLineIn, int]]]:
    """Labor total, materials total and (line, line total), all integer tyiyn (EST-05)."""
    item_ids = {line.inventory_item_id for line in body.lines if line.inventory_item_id}
    if item_ids:
        found = set(
            db.scalars(
                select(InventoryItem.id).where(
                    InventoryItem.organization_id == ctx.org_id,
                    InventoryItem.id.in_(item_ids),
                )
            ).all()
        )
        missing = item_ids - found
        if missing:
            raise ApiError(
                404,
                "INVENTORY_ITEM_NOT_FOUND",
                "Inventory item not found",
                {"inventory_item_ids": sorted(str(i) for i in missing)},
            )
    labor_total = money.labor_cost(body.labor_minutes, body.labor_rate_tyiyn_per_hour)
    priced = [(line, money.line_total(line.quantity, line.unit_price_tyiyn)) for line in body.lines]
    materials_total = sum(total for _, total in priced)
    return labor_total, materials_total, priced


def _write_content(db: Session, ctx: OrgContext, est: Estimate, body: s.EstimateIn) -> None:
    labor_total, materials_total, priced = _lines_with_totals(db, ctx, body)
    est.labor_minutes = body.labor_minutes
    est.labor_rate_tyiyn_per_hour = body.labor_rate_tyiyn_per_hour
    est.labor_total_tyiyn = labor_total
    est.materials_total_tyiyn = materials_total
    est.total_tyiyn = labor_total + materials_total
    for line, total in priced:
        db.add(
            EstimateLine(
                organization_id=ctx.org_id,
                estimate_id=est.id,
                inventory_item_id=line.inventory_item_id,
                description=line.description,
                quantity=line.quantity,
                unit_price_tyiyn=line.unit_price_tyiyn,
                line_total_tyiyn=total,
            )
        )


def _content_snapshot(est: Estimate) -> dict[str, object]:
    return {
        "version": est.version,
        "status": est.status,
        "labor_minutes": est.labor_minutes,
        "labor_rate_tyiyn_per_hour": est.labor_rate_tyiyn_per_hour,
        "total_tyiyn": est.total_tyiyn,
        "request_id": est.request_id,
    }


def _check_request_open(req: ServiceRequest) -> None:
    if req.status in CLOSED_FOR_ESTIMATES:
        raise ApiError(
            409,
            "REQUEST_NOT_ESTIMABLE",
            f"A {req.status} request gets no new estimate versions",
            {"status": req.status},
        )


def create_estimate(
    db: Session, ctx: OrgContext, request_id: uuid.UUID, body: s.EstimateIn
) -> s.EstimateOut:
    """New DRAFT version (EST-01/02). Its number is the next one for the request."""
    req = get_visible_request(db, ctx, request_id, lock=True)
    _check_request_open(req)
    draft = db.scalar(
        select(Estimate.id).where(
            Estimate.organization_id == ctx.org_id,
            Estimate.request_id == req.id,
            Estimate.status == EstimateStatus.DRAFT.value,
        )
    )
    if draft is not None:
        raise ApiError(
            409,
            "DRAFT_EXISTS",
            "This request already has a draft estimate; edit or withdraw it",
            {"estimate_id": str(draft)},
        )
    last_version = db.scalar(
        select(func.max(Estimate.version)).where(
            Estimate.organization_id == ctx.org_id, Estimate.request_id == req.id
        )
    )
    current = current_sent_estimate(db, req)
    est = Estimate(
        organization_id=ctx.org_id,
        request_id=req.id,
        version=(last_version or 0) + 1,
        status=EstimateStatus.DRAFT.value,
        supersedes_id=current.id if current is not None else None,
        created_by_user_id=ctx.user_id,
    )
    db.add(est)
    db.flush()  # assigns est.id for the lines
    _write_content(db, ctx, est, body)
    audit(db, ctx, "estimate.created", "estimate", est.id, None, _content_snapshot(est))
    db.commit()
    return estimate_out(db, est)


def _require_draft(est: Estimate) -> None:
    if est.status != EstimateStatus.DRAFT:
        raise ApiError(
            409,
            "ESTIMATE_IMMUTABLE",
            "A submitted estimate cannot be changed; create a new version",
            {"status": est.status, "version": est.version},
        )


def update_draft(
    db: Session, ctx: OrgContext, estimate_id: uuid.UUID, body: s.EstimateIn
) -> s.EstimateOut:
    """Replace the content of a DRAFT (lines are replaced as a whole)."""
    est, req = _get_estimate(db, ctx, estimate_id, lock_request=True)
    _require_draft(est)
    _check_request_open(req)
    before = _content_snapshot(est)
    for line in db.scalars(select(EstimateLine).where(EstimateLine.estimate_id == est.id)).all():
        db.delete(line)
    db.flush()
    _write_content(db, ctx, est, body)
    audit(db, ctx, "estimate.updated", "estimate", est.id, before, _content_snapshot(est))
    db.commit()
    return estimate_out(db, est)


def submit(db: Session, ctx: OrgContext, estimate_id: uuid.UUID) -> s.EstimateOut:
    """DRAFT -> AWAITING_APPROVAL. The previous current version becomes SUPERSEDED."""
    est, req = _get_estimate(db, ctx, estimate_id, lock_request=True)
    if est.status != EstimateStatus.DRAFT:
        raise ApiError(
            409,
            "ESTIMATE_NOT_DRAFT",
            "Only a draft can be submitted",
            {"status": est.status, "version": est.version},
        )
    _check_request_open(req)
    if req.customer_membership_id is None:
        raise ApiError(
            409,
            "NO_CUSTOMER_TO_APPROVE",
            "This request has no customer who could approve an estimate",
        )
    previous = current_sent_estimate(db, req)
    if previous is not None:
        # Free the "one current version" slot before this draft takes it.
        db.execute(
            update(Estimate)
            .where(Estimate.id == previous.id, Estimate.status.in_(SENT_STATUSES))
            .values(status=EstimateStatus.SUPERSEDED.value, updated_at=func.now())
        )
        est.supersedes_id = previous.id
    est.status = EstimateStatus.AWAITING_APPROVAL.value
    est.submitted_at = utcnow()
    db.flush()
    after = {
        **_content_snapshot(est),
        "superseded_id": previous.id if previous is not None else None,
    }
    audit(db, ctx, "estimate.submitted", "estimate", est.id, {"status": "DRAFT"}, after)
    if previous is not None:
        audit(
            db,
            ctx,
            "estimate.superseded",
            "estimate",
            previous.id,
            {"status": previous.status, "version": previous.version},
            {"status": "SUPERSEDED", "by_estimate_id": est.id, "request_id": req.id},
        )
    sla.sync_estimate_pause(db, req, actor_user_id=ctx.user_id)  # SLA-03: clock paused
    notifications.estimate_submitted(db, ctx, req, est)
    db.commit()
    return estimate_out(db, est)


def withdraw(
    db: Session, ctx: OrgContext, estimate_id: uuid.UUID, body: s.WithdrawIn
) -> s.EstimateOut:
    """Withdraw a draft, a waiting or a rejected version without a replacement (EST-04).

    There is no WITHDRAWN status in the spec: the version becomes SUPERSEDED, the reason
    is kept in the audit trail. Work may then start (no current sent version left).
    """
    est, req = _get_estimate(db, ctx, estimate_id, lock_request=True)
    before_status = est.status
    changed = db.execute(
        update(Estimate)
        .where(
            Estimate.id == est.id,
            Estimate.organization_id == ctx.org_id,
            Estimate.status.in_(WITHDRAWABLE_STATUSES),
        )
        .values(status=EstimateStatus.SUPERSEDED.value, updated_at=func.now())
        .returning(Estimate.id)
    ).first()
    if changed is None:
        raise ApiError(
            409,
            "ESTIMATE_NOT_WITHDRAWABLE",
            "Only a draft, a waiting or a rejected estimate can be withdrawn",
            {"status": est.status, "version": est.version},
        )
    db.refresh(est)
    audit(
        db,
        ctx,
        "estimate.withdrawn",
        "estimate",
        est.id,
        {"status": before_status, "version": est.version},
        {"status": est.status, "reason": body.reason, "request_id": est.request_id},
    )
    sla.sync_estimate_pause(db, req, actor_user_id=ctx.user_id)  # SLA-03: may resume
    events.request_changed(db, req, "estimate.withdrawn")
    db.commit()
    return estimate_out(db, est)


# --- customer decision ------------------------------------------------------------------------


def decide(
    db: Session,
    ctx: OrgContext,
    estimate_id: uuid.UUID,
    *,
    approve: bool,
    reason: str | None,
    idempotency_key: str | None,
) -> s.EstimateOut:
    """Approve or reject a waiting version (EST-03). Exactly one of two concurrent
    decisions wins: the second conditional UPDATE finds no AWAITING_APPROVAL row -> 409.
    """
    decision = EstimateStatus.APPROVED if approve else EstimateStatus.REJECTED

    def execute() -> s.EstimateOut:
        # Lock the request first, like submit/withdraw do: same lock order, no deadlock,
        # and the SLA pause is decided on a stable request row.
        est, req = _get_estimate(db, ctx, estimate_id, lock_request=True)
        if req.status in (RequestStatus.CLOSED, RequestStatus.CANCELED):
            raise ApiError(409, "REQUEST_FINAL", f"A {req.status} request can no longer change")
        changed = db.execute(
            update(Estimate)
            .where(
                Estimate.id == est.id,
                Estimate.organization_id == ctx.org_id,
                Estimate.status == EstimateStatus.AWAITING_APPROVAL.value,
            )
            .values(
                status=decision.value,
                decided_by_user_id=ctx.user_id,
                decided_at=func.now(),
                rejection_reason=reason,
                updated_at=func.now(),
            )
            .returning(Estimate.id)
        ).first()
        db.refresh(est)
        if changed is None:
            raise ApiError(
                409,
                "ESTIMATE_NOT_AWAITING_APPROVAL",
                "This estimate is not waiting for a decision any more",
                {"status": est.status, "version": est.version},
            )
        audit(
            db,
            ctx,
            f"estimate.{decision.value.lower()}",
            "estimate",
            est.id,
            {"status": EstimateStatus.AWAITING_APPROVAL.value, "version": est.version},
            {
                "status": est.status,
                "version": est.version,
                "reason": reason,
                "request_id": est.request_id,
                "total_tyiyn": est.total_tyiyn,
            },
        )
        sla.sync_estimate_pause(db, req, actor_user_id=ctx.user_id)  # SLA-03: resumed
        notifications.estimate_decided(db, ctx, req, est)
        db.flush()
        return estimate_out(db, est)

    return idempotency.run(
        db,
        ctx,
        scope="estimate.decision",
        key=idempotency_key,
        payload={"estimate_id": estimate_id, "decision": decision.value, "reason": reason},
        execute=execute,
        out_model=s.EstimateOut,
    )
