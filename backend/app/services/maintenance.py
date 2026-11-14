"""Preventive maintenance plans and request generation (PM-01..05).

Plans are managed by DISPATCHER and ADMIN (routers enforce the role, every query is
filtered by the caller's organization; another org's plan is 404).

Generation (`generate_org`) creates one SUBMITTED request per due occurrence, up to an
`as_of` date inclusive. A request is created through the same code path as a customer
request (`services.requests.record_created`: status history, audit, asset history, SLA
STARTED, live event), so it follows the shared lifecycle (PM-04).

Exactly once per occurrence (PM-03), even when two runs overlap:
1. the plans (and their assets) are locked `FOR UPDATE` in id order, so two runs for
   the same plan queue up; the second one sees what the first committed;
2. the row itself is inserted with `INSERT ... ON CONFLICT (maintenance_plan_id,
   occurrence_date) DO NOTHING RETURNING id`: the database UNIQUE constraint is the final
   guard. Only the run that actually inserted the row writes history, audit and SLA.

A disabled plan or a RETIRED asset generates nothing; requests generated earlier stay.
"""

import uuid
from collections.abc import Sequence
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.domain.pm_schedule import next_occurrence, occurrence
from app.models import (
    Asset,
    MaintenancePlan,
    Organization,
    Property,
    ServiceCategory,
    ServiceRequest,
)
from app.models.enums import AssetStatus, PlanFrequency, Priority, RequestStatus
from app.schemas import maintenance as s
from app.schemas.common import Page, PageParams
from app.services import idempotency
from app.services.assets import add_asset_history
from app.services.audit import safe_snapshot
from app.services.common import audit, count_and_page, get_in_org, utcnow
from app.services.requests import active_category, record_created

PLAN_FIELDS = (
    "asset_id",
    "category_id",
    "title",
    "description",
    "priority",
    "first_date",
    "frequency",
    "is_active",
)
# How far ahead the API may generate (the CLI has no limit: it is an operator tool).
MAX_DAYS_AHEAD = 366


def org_today(timezone: str) -> date:
    return utcnow().astimezone(ZoneInfo(timezone)).date()


# --- reading -----------------------------------------------------------------------------


def _plans_out(db: Session, ctx: OrgContext, plans: Sequence[MaintenancePlan]) -> list[s.PlanOut]:
    if not plans:
        return []
    assets = {
        a.id: a for a in db.scalars(select(Asset).where(Asset.id.in_({p.asset_id for p in plans})))
    }
    categories = {
        c.id: c
        for c in db.scalars(
            select(ServiceCategory).where(ServiceCategory.id.in_({p.category_id for p in plans}))
        )
    }
    stats = {
        plan_id: (count, last)
        for plan_id, count, last in db.execute(
            select(
                ServiceRequest.maintenance_plan_id,
                func.count(),
                func.max(ServiceRequest.occurrence_date),
            )
            .where(
                ServiceRequest.organization_id == ctx.org_id,
                ServiceRequest.maintenance_plan_id.in_([p.id for p in plans]),
            )
            .group_by(ServiceRequest.maintenance_plan_id)
        ).all()
    }
    today = org_today(ctx.org.timezone)
    out = []
    for p in plans:
        asset, category = assets[p.asset_id], categories[p.category_id]
        count, last = stats.get(p.id, (0, None))
        upcoming = None
        if p.is_active and asset.status != AssetStatus.RETIRED:
            upcoming = next_occurrence(p.first_date, p.frequency, today)
        out.append(
            s.PlanOut(
                id=p.id,
                asset_id=asset.id,
                asset_code=asset.code,
                asset_name=asset.name,
                asset_status=AssetStatus(asset.status),
                category_id=category.id,
                category_name=category.name,
                title=p.title,
                description=p.description,
                priority=Priority(p.priority),
                first_date=p.first_date,
                frequency=PlanFrequency(p.frequency),
                is_active=p.is_active,
                next_occurrence=upcoming,
                generated_count=count,
                last_occurrence_date=last,
                created_at=p.created_at,
                updated_at=p.updated_at,
            )
        )
    return out


def _get_plan(db: Session, ctx: OrgContext, plan_id: uuid.UUID, *, lock: bool = False):
    return get_in_org(db, MaintenancePlan, plan_id, ctx, lock=lock, not_found_code="PLAN_NOT_FOUND")


def list_plans(
    db: Session,
    ctx: OrgContext,
    page: PageParams,
    *,
    asset_id: uuid.UUID | None,
    is_active: bool | None,
) -> Page[s.PlanOut]:
    stmt = select(MaintenancePlan).where(MaintenancePlan.organization_id == ctx.org_id)
    if asset_id is not None:
        stmt = stmt.where(MaintenancePlan.asset_id == asset_id)
    if is_active is not None:
        stmt = stmt.where(MaintenancePlan.is_active.is_(is_active))
    total, paged = count_and_page(
        db, stmt.order_by(MaintenancePlan.title, MaintenancePlan.id), page
    )
    plans = db.scalars(paged).all()
    return Page(items=_plans_out(db, ctx, plans), total=total, limit=page.limit, offset=page.offset)


def get_plan(db: Session, ctx: OrgContext, plan_id: uuid.UUID) -> s.PlanOut:
    return _plans_out(db, ctx, [_get_plan(db, ctx, plan_id)])[0]


def list_plan_requests(
    db: Session, ctx: OrgContext, plan_id: uuid.UUID, page: PageParams
) -> Page[s.PlanRequestItem]:
    """History of the plan (PM-05): generated requests, newest occurrence first."""
    plan = _get_plan(db, ctx, plan_id)
    stmt = (
        select(ServiceRequest)
        .where(
            ServiceRequest.organization_id == ctx.org_id,
            ServiceRequest.maintenance_plan_id == plan.id,
        )
        .order_by(ServiceRequest.occurrence_date.desc(), ServiceRequest.id)
    )
    total, paged = count_and_page(db, stmt, page)
    return Page(
        items=[s.PlanRequestItem.model_validate(r) for r in db.scalars(paged).all()],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


# --- writing -----------------------------------------------------------------------------


def _check_asset_retired(asset: Asset) -> None:
    if asset.status == AssetStatus.RETIRED:
        raise ApiError(409, "ASSET_RETIRED", "A retired asset cannot get maintenance plans")


def create_plan(db: Session, ctx: OrgContext, body: s.PlanIn) -> s.PlanOut:
    asset = get_in_org(db, Asset, body.asset_id, ctx, not_found_code="ASSET_NOT_FOUND")
    _check_asset_retired(asset)
    if asset.status != AssetStatus.ACTIVE:
        raise ApiError(409, "ASSET_NOT_ACTIVE", "A maintenance plan needs an ACTIVE asset")
    active_category(db, ctx, body.category_id)
    plan = MaintenancePlan(
        organization_id=ctx.org_id,
        asset_id=asset.id,
        category_id=body.category_id,
        title=body.title,
        description=body.description,
        priority=body.priority.value,
        first_date=body.first_date,
        frequency=body.frequency.value,
        created_by_user_id=ctx.user_id,
    )
    db.add(plan)
    db.flush()
    audit(
        db,
        ctx,
        "pm_plan.created",
        "maintenance_plan",
        plan.id,
        None,
        safe_snapshot(plan, PLAN_FIELDS),
    )
    add_asset_history(
        db,
        organization_id=ctx.org_id,
        asset_id=asset.id,
        event_type="PM_PLAN_CREATED",
        summary=f"Maintenance plan '{plan.title}': {plan.frequency} from {plan.first_date}",
        actor_user_id=ctx.user_id,
    )
    db.commit()
    return get_plan(db, ctx, plan.id)


def update_plan(db: Session, ctx: OrgContext, plan_id: uuid.UUID, body: s.PlanPatch) -> s.PlanOut:
    plan = _get_plan(db, ctx, plan_id, lock=True)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        if value is None:
            raise ApiError(422, "VALIDATION_ERROR", f"{key} cannot be null")
    if changes.get("is_active") is True and not plan.is_active:
        asset = db.get(Asset, plan.asset_id)
        if asset is not None:
            _check_asset_retired(asset)
    before = safe_snapshot(plan, PLAN_FIELDS)
    for key, value in changes.items():
        setattr(plan, key, value.value if isinstance(value, Priority) else value)
    after = safe_snapshot(plan, PLAN_FIELDS)
    if after != before:
        audit(db, ctx, "pm_plan.updated", "maintenance_plan", plan.id, before, after)
        if before["is_active"] != after["is_active"]:
            add_asset_history(
                db,
                organization_id=ctx.org_id,
                asset_id=plan.asset_id,
                event_type="PM_PLAN_ENABLED" if plan.is_active else "PM_PLAN_DISABLED",
                summary=f"Maintenance plan '{plan.title}'",
                actor_user_id=ctx.user_id,
            )
    db.commit()
    return get_plan(db, ctx, plan.id)


# --- generation (PM-02/03/04) --------------------------------------------------------------


def _due_plans(db: Session, organization_id: uuid.UUID, as_of: date):
    """Active plans with a first date up to `as_of`, locked with their assets (id order).

    Locking the asset too means a concurrent "retire asset" either commits first (then
    this run sees RETIRED) or waits until this run has finished.
    """
    return db.execute(
        select(
            MaintenancePlan,
            Asset,
            ServiceCategory.is_active,
            Property.customer_membership_id,
        )
        .join(
            Asset,
            and_(
                Asset.id == MaintenancePlan.asset_id,
                Asset.organization_id == MaintenancePlan.organization_id,
            ),
        )
        .join(
            ServiceCategory,
            and_(
                ServiceCategory.id == MaintenancePlan.category_id,
                ServiceCategory.organization_id == MaintenancePlan.organization_id,
            ),
        )
        .join(
            Property,
            and_(
                Property.id == Asset.property_id,
                Property.organization_id == Asset.organization_id,
            ),
        )
        .where(
            MaintenancePlan.organization_id == organization_id,
            MaintenancePlan.is_active.is_(True),
            MaintenancePlan.first_date <= as_of,
        )
        .order_by(MaintenancePlan.id)
        .with_for_update(of=[MaintenancePlan, Asset])
        .execution_options(populate_existing=True)
    ).all()


def generate_org(
    db: Session,
    organization_id: uuid.UUID,
    as_of: date,
    *,
    actor_user_id: uuid.UUID | None = None,
    request_id: str | None = None,
    ip: str | None = None,
) -> s.GenerateResult:
    """Create the missing requests of every due occurrence <= `as_of`. Does not commit."""
    result = s.GenerateResult(as_of=as_of, organizations=1)
    rows = _due_plans(db, organization_id, as_of)
    result.plans_checked = len(rows)
    for plan, asset, category_active, owner_membership_id in rows:
        if asset.status == AssetStatus.RETIRED:
            result.skipped.append(s.SkippedPlan(plan_id=plan.id, reason="ASSET_RETIRED"))
            continue
        if not category_active:
            result.skipped.append(s.SkippedPlan(plan_id=plan.id, reason="CATEGORY_INACTIVE"))
            continue
        existing = set(
            db.scalars(
                select(ServiceRequest.occurrence_date).where(
                    ServiceRequest.organization_id == organization_id,
                    ServiceRequest.maintenance_plan_id == plan.id,
                )
            )
        )
        n = 0
        while (day := occurrence(plan.first_date, plan.frequency, n)) <= as_of:
            n += 1
            if day in existing:
                result.already_existing += 1
                continue
            new_id = db.scalar(
                insert(ServiceRequest)
                .values(
                    organization_id=organization_id,
                    title=plan.title,
                    description=plan.description,
                    category_id=plan.category_id,
                    property_id=asset.property_id,
                    asset_id=asset.id,
                    priority=plan.priority,
                    status=RequestStatus.SUBMITTED.value,
                    # The owner of the site sees the planned work and confirms it.
                    customer_membership_id=owner_membership_id,
                    created_by_user_id=actor_user_id,
                    maintenance_plan_id=plan.id,
                    occurrence_date=day,
                )
                .on_conflict_do_nothing(
                    index_elements=[
                        ServiceRequest.maintenance_plan_id,
                        ServiceRequest.occurrence_date,
                    ]
                )
                .returning(ServiceRequest.id)
            )
            if new_id is None:  # another run inserted it first: nothing else to do
                result.already_existing += 1
                continue
            req = db.get(ServiceRequest, new_id)
            if req is None:  # pragma: no cover - just inserted in this transaction
                raise LookupError(f"request {new_id} vanished")
            record_created(db, req, actor_user_id=actor_user_id, request_id=request_id, ip=ip)
            result.created += 1
            result.created_request_ids.append(req.id)
    return result


def generate_in_org(
    db: Session, ctx: OrgContext, body: s.GenerateIn, key: str | None
) -> s.GenerateResult:
    """API: generate for the caller's organization. Optional `Idempotency-Key`."""
    today = org_today(ctx.org.timezone)
    as_of = body.as_of or today
    if as_of > today + timedelta(days=MAX_DAYS_AHEAD):
        raise ApiError(
            422,
            "AS_OF_TOO_FAR",
            f"as_of may be at most {MAX_DAYS_AHEAD} days after today",
            {"max": (today + timedelta(days=MAX_DAYS_AHEAD)).isoformat()},
        )
    return idempotency.run(
        db,
        ctx,
        scope="pm.generate",
        key=key,
        payload={"as_of": body.as_of.isoformat() if body.as_of else None},
        execute=lambda: generate_org(
            db,
            ctx.org_id,
            as_of,
            actor_user_id=ctx.user_id,
            request_id=ctx.auth.request_id,
            ip=ctx.auth.ip,
        ),
        out_model=s.GenerateResult,
    )


def generate_all(db: Session, as_of: date | None = None) -> s.GenerateResult:
    """`python -m app.cli pm-generate`: every active org, one transaction per org.

    Without `as_of` each organization uses today in its own timezone.
    """
    total = s.GenerateResult(as_of=as_of)
    orgs = db.execute(
        select(Organization.id, Organization.timezone)
        .where(Organization.is_active.is_(True))
        .order_by(Organization.id)
    ).all()
    for org_id, timezone in orgs:
        result = generate_org(db, org_id, as_of or org_today(timezone))
        db.commit()
        total.organizations += 1
        total.plans_checked += result.plans_checked
        total.created += result.created
        total.already_existing += result.already_existing
        total.skipped.extend(result.skipped)
        total.created_request_ids.extend(result.created_request_ids)
    return total
