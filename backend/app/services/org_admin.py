"""Org administration (ORG-01..05). Every change writes an AuditEvent in the same
transaction, with safe before/after snapshots.

All lookups are filtered by the caller's organization_id: an id of another org is
reported as "not found" (404), never as "forbidden".
"""

import uuid
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.core.security import hash_password
from app.models import (
    CategoryRequiredSkill,
    OrganizationMembership,
    OrgHoliday,
    OrgWorkingHours,
    ServiceCategory,
    Skill,
    TechnicianAvailability,
    TechnicianProfile,
    TechnicianSkill,
    TechnicianTimeOff,
    User,
)
from app.models.enums import Role
from app.schemas import admin as s
from app.schemas import scheduling as sched
from app.schemas.common import Page, PageParams
from app.services import sla
from app.services.audit import safe_snapshot
from app.services.auth import normalize_email, revoke_all_sessions
from app.services.common import audit, commit_or_conflict, get_in_org
from app.services.scheduling import time_off_out

ORG_FIELDS = ("name", "slug", "timezone", "currency")
MEMBER_FIELDS = ("user_id", "role", "is_active")
SKILL_FIELDS = ("name", "is_active")
CATEGORY_FIELDS = ("name", "description", "default_duration_minutes", "is_active")
TECH_FIELDS = ("membership_id", "notes", "is_active")


_audit = audit
_get_in_org = get_in_org
_commit_or_conflict = commit_or_conflict


# --- settings -------------------------------------------------------------------------


def update_settings(db: Session, ctx: OrgContext, patch: s.OrgSettingsPatch) -> s.OrgSettingsOut:
    org = ctx.org
    before = safe_snapshot(org, ORG_FIELDS)
    changes = patch.model_dump(exclude_unset=True, exclude_none=True)
    for key, value in changes.items():
        setattr(org, key, value)
    if changes:
        if "timezone" in changes:
            db.flush()
            sla.refresh_open(db, org.id)  # local working hours now mean other instants
        _audit(
            db,
            ctx,
            "org.settings_updated",
            "organization",
            org.id,
            before,
            safe_snapshot(org, ORG_FIELDS),
        )
        db.commit()
    return s.OrgSettingsOut.model_validate(org)


def get_working_hours(db: Session, ctx: OrgContext) -> s.WorkingHours:
    rows = db.scalars(
        select(OrgWorkingHours)
        .where(OrgWorkingHours.organization_id == ctx.org_id)
        .order_by(OrgWorkingHours.weekday, OrgWorkingHours.start_time)
    ).all()
    return s.WorkingHours(intervals=[s.WorkingInterval.model_validate(r) for r in rows])


def replace_working_hours(db: Session, ctx: OrgContext, body: s.WorkingHours) -> s.WorkingHours:
    before = get_working_hours(db, ctx)
    db.execute(delete(OrgWorkingHours).where(OrgWorkingHours.organization_id == ctx.org_id))
    for item in body.intervals:
        db.add(
            OrgWorkingHours(
                organization_id=ctx.org_id,
                weekday=item.weekday,
                start_time=item.start_time,
                end_time=item.end_time,
            )
        )
    _audit(
        db,
        ctx,
        "org.working_hours_replaced",
        "organization",
        ctx.org_id,
        before.model_dump(mode="json"),
        body.model_dump(mode="json"),
    )
    sla.refresh_open(db, ctx.org_id)  # SLA-01: deadlines follow the new working hours
    db.commit()
    return get_working_hours(db, ctx)


# --- holidays -------------------------------------------------------------------------


def list_holidays(db: Session, ctx: OrgContext, page: PageParams) -> Page[s.HolidayOut]:
    base = select(OrgHoliday).where(OrgHoliday.organization_id == ctx.org_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(base.order_by(OrgHoliday.day).limit(page.limit).offset(page.offset)).all()
    return Page(
        items=[s.HolidayOut.model_validate(r) for r in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


def create_holiday(db: Session, ctx: OrgContext, body: s.HolidayIn) -> s.HolidayOut:
    holiday = OrgHoliday(organization_id=ctx.org_id, day=body.day, name=body.name)
    db.add(holiday)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, "HOLIDAY_EXISTS", "A holiday on this date already exists") from exc
    _audit(
        db,
        ctx,
        "org.holiday_added",
        "holiday",
        holiday.id,
        None,
        safe_snapshot(holiday, ("day", "name")),
    )
    sla.refresh_open(db, ctx.org_id)  # SLA-02: a holiday is not working time
    db.commit()
    return s.HolidayOut.model_validate(holiday)


def delete_holiday(db: Session, ctx: OrgContext, holiday_id: uuid.UUID) -> None:
    holiday = _get_in_org(db, OrgHoliday, holiday_id, ctx, lock=True)
    _audit(
        db,
        ctx,
        "org.holiday_removed",
        "holiday",
        holiday.id,
        safe_snapshot(holiday, ("day", "name")),
        None,
    )
    db.delete(holiday)
    sla.refresh_open(db, ctx.org_id)
    db.commit()


# --- members --------------------------------------------------------------------------


def _member_out(m: OrganizationMembership, u: User, tech_id: uuid.UUID | None) -> s.MemberOut:
    return s.MemberOut(
        membership_id=m.id,
        user_id=u.id,
        email=u.email,
        full_name=u.full_name,
        role=Role(m.role),
        is_active=m.is_active,
        technician_profile_id=tech_id,
    )


def _members_query(ctx: OrgContext):
    return (
        select(OrganizationMembership, User, TechnicianProfile.id)
        .join(User, User.id == OrganizationMembership.user_id)
        .outerjoin(TechnicianProfile, TechnicianProfile.membership_id == OrganizationMembership.id)
        .where(OrganizationMembership.organization_id == ctx.org_id)
    )


def list_members(
    db: Session,
    ctx: OrgContext,
    page: PageParams,
    *,
    role: Role | None,
    is_active: bool | None,
    q: str | None,
) -> Page[s.MemberOut]:
    stmt = _members_query(ctx)
    if role is not None:
        stmt = stmt.where(OrganizationMembership.role == role.value)
    if is_active is not None:
        stmt = stmt.where(OrganizationMembership.is_active.is_(is_active))
    if q:
        pattern = f"%{q.lower()}%"  # bound parameter, never concatenated into SQL
        stmt = stmt.where(
            func.lower(User.full_name).like(pattern) | func.lower(User.email).like(pattern)
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(
        stmt.order_by(User.full_name, OrganizationMembership.id)
        .limit(page.limit)
        .offset(page.offset)
    ).all()
    return Page(
        items=[_member_out(m, u, t) for m, u, t in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


def _get_member(db: Session, ctx: OrgContext, membership_id: uuid.UUID) -> s.MemberOut:
    row = db.execute(_members_query(ctx).where(OrganizationMembership.id == membership_id)).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Member not found")
    m, u, t = row
    return _member_out(m, u, t)


def _ensure_technician_profile(db: Session, membership: OrganizationMembership) -> None:
    profile = db.scalar(
        select(TechnicianProfile).where(TechnicianProfile.membership_id == membership.id)
    )
    if profile is None:
        db.add(
            TechnicianProfile(
                organization_id=membership.organization_id, membership_id=membership.id
            )
        )
    elif not profile.is_active:
        profile.is_active = True


def _deactivate_technician_profile(db: Session, membership: OrganizationMembership) -> None:
    profile = db.scalar(
        select(TechnicianProfile).where(TechnicianProfile.membership_id == membership.id)
    )
    if profile is not None:
        profile.is_active = False


def create_member(db: Session, ctx: OrgContext, body: s.MemberCreate) -> s.MemberOut:
    email = normalize_email(body.email)
    user = db.scalar(select(User).where(User.email == email))
    created_user = False
    if user is None:
        if body.password is None:
            raise ApiError(422, "PASSWORD_REQUIRED", "Password is required for a new user")
        user = User(
            email=email, full_name=body.full_name, password_hash=hash_password(body.password)
        )
        db.add(user)
        created_user = True
        try:
            db.flush()
        except IntegrityError as exc:  # concurrent creation of the same email
            db.rollback()
            raise ApiError(409, "USER_EXISTS", "A user with this email already exists") from exc

    membership = OrganizationMembership(
        organization_id=ctx.org_id, user_id=user.id, role=body.role.value
    )
    db.add(membership)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, "MEMBERSHIP_EXISTS", "This user is already a member") from exc
    if body.role is Role.TECHNICIAN:
        _ensure_technician_profile(db, membership)
    _audit(
        db,
        ctx,
        "membership.created",
        "membership",
        membership.id,
        None,
        {**safe_snapshot(membership, MEMBER_FIELDS), "email": email, "new_user": created_user},
    )
    db.commit()
    return _get_member(db, ctx, membership.id)


def _lock_active_admins(db: Session, ctx: OrgContext) -> list[uuid.UUID]:
    """Lock every active admin membership of the org (row locks, FOR UPDATE).

    Two admins demoting each other concurrently are serialized here, so the org can
    never end up without an active admin.
    """
    return list(
        db.scalars(
            select(OrganizationMembership.id)
            .where(
                OrganizationMembership.organization_id == ctx.org_id,
                OrganizationMembership.role == Role.ADMIN.value,
                OrganizationMembership.is_active.is_(True),
            )
            .order_by(OrganizationMembership.id)
            .with_for_update()
        )
    )


def update_member(
    db: Session, ctx: OrgContext, membership_id: uuid.UUID, patch: s.MemberPatch
) -> s.MemberOut:
    active_admins = _lock_active_admins(db, ctx)
    membership = _get_in_org(db, OrganizationMembership, membership_id, ctx, lock=True)
    before = safe_snapshot(membership, MEMBER_FIELDS)

    new_role = patch.role.value if patch.role is not None else membership.role
    new_active = patch.is_active if patch.is_active is not None else membership.is_active

    loses_admin = membership.id in active_admins and (
        new_role != Role.ADMIN.value or not new_active
    )
    if loses_admin and len(active_admins) <= 1:
        raise ApiError(409, "LAST_ADMIN", "The organization must keep at least one active admin")

    if membership.is_active and not new_active:
        other_active = db.scalar(
            select(func.count())
            .select_from(OrganizationMembership)
            .where(
                OrganizationMembership.user_id == membership.user_id,
                OrganizationMembership.is_active.is_(True),
                OrganizationMembership.id != membership.id,
            )
        )
        if not other_active:
            # No org left to work in: end every session now (ROLE-05). Done before the
            # membership flag flips, so the audit event also lands in this org.
            revoke_all_sessions(
                db,
                user_id=membership.user_id,
                reason="membership_disabled",
                actor_user_id=ctx.user_id,
                request_id=ctx.auth.request_id,
                ip=ctx.auth.ip,
            )

    role_changed = new_role != membership.role
    active_changed = new_active != membership.is_active
    membership.role = new_role
    membership.is_active = new_active

    if new_role == Role.TECHNICIAN.value and new_active:
        _ensure_technician_profile(db, membership)
    elif role_changed or active_changed:
        _deactivate_technician_profile(db, membership)

    after = safe_snapshot(membership, MEMBER_FIELDS)
    if role_changed:
        _audit(db, ctx, "membership.role_changed", "membership", membership.id, before, after)
    if active_changed:
        action = "membership.activated" if new_active else "membership.deactivated"
        _audit(db, ctx, action, "membership", membership.id, before, after)
    db.commit()
    return _get_member(db, ctx, membership.id)


# --- skills ---------------------------------------------------------------------------


def list_skills(db: Session, ctx: OrgContext, page: PageParams) -> Page[s.SkillOut]:
    base = select(Skill).where(Skill.organization_id == ctx.org_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(base.order_by(Skill.name).limit(page.limit).offset(page.offset)).all()
    return Page(
        items=[s.SkillOut.model_validate(r) for r in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


def create_skill(db: Session, ctx: OrgContext, body: s.SkillIn) -> s.SkillOut:
    skill = Skill(organization_id=ctx.org_id, name=body.name.strip())
    db.add(skill)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, "SKILL_EXISTS", "A skill with this name already exists") from exc
    _audit(db, ctx, "skill.created", "skill", skill.id, None, safe_snapshot(skill, SKILL_FIELDS))
    db.commit()
    return s.SkillOut.model_validate(skill)


def update_skill(
    db: Session, ctx: OrgContext, skill_id: uuid.UUID, patch: s.SkillPatch
) -> s.SkillOut:
    skill = _get_in_org(db, Skill, skill_id, ctx, lock=True)
    before = safe_snapshot(skill, SKILL_FIELDS)
    for key, value in patch.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(skill, key, value.strip() if isinstance(value, str) else value)
    _audit(db, ctx, "skill.updated", "skill", skill.id, before, safe_snapshot(skill, SKILL_FIELDS))
    _commit_or_conflict(db, "SKILL_EXISTS", "A skill with this name already exists")
    return s.SkillOut.model_validate(skill)


def _check_skills_in_org(
    db: Session, ctx: OrgContext, skill_ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    unique_ids = list(dict.fromkeys(skill_ids))
    if not unique_ids:
        return []
    found = set(
        db.scalars(
            select(Skill.id).where(
                Skill.organization_id == ctx.org_id,
                Skill.id.in_(unique_ids),
                Skill.is_active.is_(True),
            )
        )
    )
    missing = [str(i) for i in unique_ids if i not in found]
    if missing:
        raise ApiError(404, "SKILL_NOT_FOUND", "Skill not found", {"skill_ids": missing})
    return unique_ids


# --- categories -----------------------------------------------------------------------


def _category_skill_ids(db: Session, category_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(CategoryRequiredSkill.skill_id)
            .where(CategoryRequiredSkill.category_id == category_id)
            .order_by(CategoryRequiredSkill.skill_id)
        )
    )


def _category_out(db: Session, c: ServiceCategory) -> s.CategoryOut:
    return s.CategoryOut(
        id=c.id,
        name=c.name,
        description=c.description,
        default_duration_minutes=c.default_duration_minutes,
        is_active=c.is_active,
        required_skill_ids=_category_skill_ids(db, c.id),
    )


def _category_snapshot(db: Session, c: ServiceCategory) -> dict[str, Any]:
    return {
        **safe_snapshot(c, CATEGORY_FIELDS),
        "required_skill_ids": [str(i) for i in _category_skill_ids(db, c.id)],
    }


def _set_category_skills(
    db: Session, ctx: OrgContext, c: ServiceCategory, skill_ids: list[uuid.UUID]
) -> None:
    db.execute(delete(CategoryRequiredSkill).where(CategoryRequiredSkill.category_id == c.id))
    for skill_id in skill_ids:
        db.add(
            CategoryRequiredSkill(organization_id=ctx.org_id, category_id=c.id, skill_id=skill_id)
        )
    db.flush()


def list_categories(db: Session, ctx: OrgContext, page: PageParams) -> Page[s.CategoryOut]:
    base = select(ServiceCategory).where(ServiceCategory.organization_id == ctx.org_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(ServiceCategory.name).limit(page.limit).offset(page.offset)
    ).all()
    return Page(
        items=[_category_out(db, c) for c in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


def create_category(db: Session, ctx: OrgContext, body: s.CategoryIn) -> s.CategoryOut:
    skill_ids = _check_skills_in_org(db, ctx, body.required_skill_ids)
    category = ServiceCategory(
        organization_id=ctx.org_id,
        name=body.name.strip(),
        description=body.description,
        default_duration_minutes=body.default_duration_minutes,
    )
    db.add(category)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, "CATEGORY_EXISTS", "A category with this name already exists") from exc
    _set_category_skills(db, ctx, category, skill_ids)
    _audit(
        db, ctx, "category.created", "category", category.id, None, _category_snapshot(db, category)
    )
    db.commit()
    return _category_out(db, category)


def update_category(
    db: Session, ctx: OrgContext, category_id: uuid.UUID, patch: s.CategoryPatch
) -> s.CategoryOut:
    category = _get_in_org(db, ServiceCategory, category_id, ctx, lock=True)
    before = _category_snapshot(db, category)
    changes = patch.model_dump(exclude_unset=True, exclude_none=True)
    skill_ids = changes.pop("required_skill_ids", None)
    for key, value in changes.items():
        setattr(category, key, value.strip() if key == "name" else value)
    if skill_ids is not None:
        _set_category_skills(db, ctx, category, _check_skills_in_org(db, ctx, skill_ids))
    _audit(
        db,
        ctx,
        "category.updated",
        "category",
        category.id,
        before,
        _category_snapshot(db, category),
    )
    _commit_or_conflict(db, "CATEGORY_EXISTS", "A category with this name already exists")
    return _category_out(db, category)


# --- technicians ----------------------------------------------------------------------


def _tech_skill_ids(db: Session, tech_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(TechnicianSkill.skill_id)
            .where(TechnicianSkill.technician_id == tech_id)
            .order_by(TechnicianSkill.skill_id)
        )
    )


def _tech_availability(db: Session, tech_id: uuid.UUID) -> list[s.WorkingInterval]:
    rows = db.scalars(
        select(TechnicianAvailability)
        .where(TechnicianAvailability.technician_id == tech_id)
        .order_by(TechnicianAvailability.weekday, TechnicianAvailability.start_time)
    )
    return [s.WorkingInterval.model_validate(r) for r in rows]


def _technicians_query(ctx: OrgContext):
    return (
        select(TechnicianProfile, OrganizationMembership, User)
        .join(OrganizationMembership, OrganizationMembership.id == TechnicianProfile.membership_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(TechnicianProfile.organization_id == ctx.org_id)
    )


def _tech_out(
    db: Session, t: TechnicianProfile, m: OrganizationMembership, u: User
) -> s.TechnicianOut:
    return s.TechnicianOut(
        id=t.id,
        membership_id=m.id,
        user_id=u.id,
        full_name=u.full_name,
        email=u.email,
        notes=t.notes,
        is_active=t.is_active,
        skill_ids=_tech_skill_ids(db, t.id),
        availability=_tech_availability(db, t.id),
    )


def list_technicians(db: Session, ctx: OrgContext, page: PageParams) -> Page[s.TechnicianOut]:
    stmt = _technicians_query(ctx)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(
        stmt.order_by(User.full_name, TechnicianProfile.id).limit(page.limit).offset(page.offset)
    ).all()
    return Page(
        items=[_tech_out(db, t, m, u) for t, m, u in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


def _get_technician(db: Session, ctx: OrgContext, tech_id: uuid.UUID) -> s.TechnicianOut:
    row = db.execute(_technicians_query(ctx).where(TechnicianProfile.id == tech_id)).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Technician not found")
    t, m, u = row
    return _tech_out(db, t, m, u)


def _tech_snapshot(db: Session, t: TechnicianProfile) -> dict[str, Any]:
    return {
        **safe_snapshot(t, TECH_FIELDS),
        "skill_ids": [str(i) for i in _tech_skill_ids(db, t.id)],
    }


def update_technician(
    db: Session, ctx: OrgContext, tech_id: uuid.UUID, patch: s.TechnicianPatch
) -> s.TechnicianOut:
    tech = _get_in_org(db, TechnicianProfile, tech_id, ctx, lock=True)
    before = _tech_snapshot(db, tech)
    for key, value in patch.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(tech, key, value)
    _audit(db, ctx, "technician.updated", "technician", tech.id, before, _tech_snapshot(db, tech))
    db.commit()
    return _get_technician(db, ctx, tech.id)


def set_technician_skills(
    db: Session, ctx: OrgContext, tech_id: uuid.UUID, body: s.TechnicianSkillsIn
) -> s.TechnicianOut:
    tech = _get_in_org(db, TechnicianProfile, tech_id, ctx, lock=True)
    skill_ids = _check_skills_in_org(db, ctx, body.skill_ids)
    before = _tech_snapshot(db, tech)
    db.execute(delete(TechnicianSkill).where(TechnicianSkill.technician_id == tech.id))
    for skill_id in skill_ids:
        db.add(
            TechnicianSkill(organization_id=ctx.org_id, technician_id=tech.id, skill_id=skill_id)
        )
    db.flush()
    _audit(
        db, ctx, "technician.skills_set", "technician", tech.id, before, _tech_snapshot(db, tech)
    )
    db.commit()
    return _get_technician(db, ctx, tech.id)


# --- technician availability and time off (SCHED-01) ------------------------------------
# The technician row is locked FOR UPDATE: an assignment being created for the same
# technician holds FOR SHARE, so the two never interleave (see services/scheduling.py).


def replace_technician_availability(
    db: Session, ctx: OrgContext, tech_id: uuid.UUID, body: s.WorkingHours
) -> s.TechnicianOut:
    """Replace the weekly availability. Existing visits are kept; a visit that no longer
    fits is shown as a conflict in the schedule."""
    tech = _get_in_org(db, TechnicianProfile, tech_id, ctx, lock=True)
    before = [i.model_dump(mode="json") for i in _tech_availability(db, tech.id)]
    db.execute(
        delete(TechnicianAvailability).where(TechnicianAvailability.technician_id == tech.id)
    )
    for item in body.intervals:
        db.add(
            TechnicianAvailability(
                organization_id=ctx.org_id,
                technician_id=tech.id,
                weekday=item.weekday,
                start_time=item.start_time,
                end_time=item.end_time,
            )
        )
    db.flush()
    _audit(
        db,
        ctx,
        "technician.availability_replaced",
        "technician",
        tech.id,
        {"availability": before},
        {"availability": [i.model_dump(mode="json") for i in body.intervals]},
    )
    db.commit()
    return _get_technician(db, ctx, tech.id)


def list_time_off(
    db: Session, ctx: OrgContext, tech_id: uuid.UUID, page: PageParams
) -> Page[sched.TimeOffOut]:
    tech = _get_in_org(db, TechnicianProfile, tech_id, ctx)
    base = select(TechnicianTimeOff).where(
        TechnicianTimeOff.organization_id == ctx.org_id,
        TechnicianTimeOff.technician_id == tech.id,
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(TechnicianTimeOff.start_at).limit(page.limit).offset(page.offset)
    )
    return Page(
        items=[time_off_out(r) for r in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


def create_time_off(
    db: Session, ctx: OrgContext, tech_id: uuid.UUID, body: sched.TimeOffIn
) -> sched.TimeOffOut:
    """Allowed even over an existing visit (sickness does not ask for permission); the
    schedule then flags that visit as a conflict for the dispatcher."""
    tech = _get_in_org(db, TechnicianProfile, tech_id, ctx, lock=True)
    row = TechnicianTimeOff(
        organization_id=ctx.org_id,
        technician_id=tech.id,
        start_at=body.start_at,
        end_at=body.end_at,
        reason=body.reason,
    )
    db.add(row)
    db.flush()
    _audit(
        db,
        ctx,
        "technician.time_off_added",
        "technician",
        tech.id,
        None,
        {
            "time_off_id": row.id,
            "start_at": row.start_at.isoformat(),
            "end_at": row.end_at.isoformat(),
            "reason": row.reason,
        },
    )
    db.commit()
    return time_off_out(row)


def delete_time_off(
    db: Session, ctx: OrgContext, tech_id: uuid.UUID, time_off_id: uuid.UUID
) -> None:
    tech = _get_in_org(db, TechnicianProfile, tech_id, ctx, lock=True)
    row = db.scalar(
        select(TechnicianTimeOff).where(
            TechnicianTimeOff.id == time_off_id,
            TechnicianTimeOff.organization_id == ctx.org_id,
            TechnicianTimeOff.technician_id == tech.id,
        )
    )
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Time off not found")
    before = {
        "time_off_id": row.id,
        "start_at": row.start_at.isoformat(),
        "end_at": row.end_at.isoformat(),
        "reason": row.reason,
    }
    db.delete(row)
    _audit(db, ctx, "technician.time_off_removed", "technician", tech.id, before, None)
    db.commit()
