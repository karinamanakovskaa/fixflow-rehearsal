"""Org administration endpoints (ORG-01..05). Role ADMIN of the org in `X-Org-Id`."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import AdminCtx, DbSession
from app.models.enums import Role
from app.schemas import admin as s
from app.schemas import scheduling as sched
from app.schemas.common import Page, PageParams, page_params
from app.services import org_admin as svc

router = APIRouter(prefix="/admin", tags=["admin"])
Paging = Annotated[PageParams, Depends(page_params)]


@router.get("/settings", response_model=s.OrgSettingsOut)
def get_settings(ctx: AdminCtx) -> s.OrgSettingsOut:
    return s.OrgSettingsOut.model_validate(ctx.org)


@router.patch("/settings", response_model=s.OrgSettingsOut)
def patch_settings(body: s.OrgSettingsPatch, ctx: AdminCtx, db: DbSession) -> s.OrgSettingsOut:
    return svc.update_settings(db, ctx, body)


@router.get("/working-hours", response_model=s.WorkingHours)
def get_working_hours(ctx: AdminCtx, db: DbSession) -> s.WorkingHours:
    return svc.get_working_hours(db, ctx)


@router.put("/working-hours", response_model=s.WorkingHours)
def put_working_hours(body: s.WorkingHours, ctx: AdminCtx, db: DbSession) -> s.WorkingHours:
    """Replace the whole weekly schedule. Weekdays without intervals are days off."""
    return svc.replace_working_hours(db, ctx, body)


@router.get("/holidays", response_model=Page[s.HolidayOut])
def list_holidays(ctx: AdminCtx, db: DbSession, page: Paging) -> Page[s.HolidayOut]:
    return svc.list_holidays(db, ctx, page)


@router.post("/holidays", response_model=s.HolidayOut, status_code=201)
def create_holiday(body: s.HolidayIn, ctx: AdminCtx, db: DbSession) -> s.HolidayOut:
    return svc.create_holiday(db, ctx, body)


@router.delete("/holidays/{holiday_id}", status_code=204)
def delete_holiday(holiday_id: uuid.UUID, ctx: AdminCtx, db: DbSession) -> Response:
    svc.delete_holiday(db, ctx, holiday_id)
    return Response(status_code=204)


@router.get("/members", response_model=Page[s.MemberOut])
def list_members(
    ctx: AdminCtx,
    db: DbSession,
    page: Paging,
    role: Role | None = None,
    is_active: bool | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[s.MemberOut]:
    return svc.list_members(db, ctx, page, role=role, is_active=is_active, q=q)


@router.post("/members", response_model=s.MemberOut, status_code=201)
def create_member(body: s.MemberCreate, ctx: AdminCtx, db: DbSession) -> s.MemberOut:
    """Add a new or existing user to this org with a role (org roles only, ORG-04)."""
    return svc.create_member(db, ctx, body)


@router.patch("/members/{membership_id}", response_model=s.MemberOut)
def patch_member(
    membership_id: uuid.UUID, body: s.MemberPatch, ctx: AdminCtx, db: DbSession
) -> s.MemberOut:
    """Change role and/or active flag. Disabling the last membership revokes sessions."""
    return svc.update_member(db, ctx, membership_id, body)


@router.get("/skills", response_model=Page[s.SkillOut])
def list_skills(ctx: AdminCtx, db: DbSession, page: Paging) -> Page[s.SkillOut]:
    return svc.list_skills(db, ctx, page)


@router.post("/skills", response_model=s.SkillOut, status_code=201)
def create_skill(body: s.SkillIn, ctx: AdminCtx, db: DbSession) -> s.SkillOut:
    return svc.create_skill(db, ctx, body)


@router.patch("/skills/{skill_id}", response_model=s.SkillOut)
def patch_skill(
    skill_id: uuid.UUID, body: s.SkillPatch, ctx: AdminCtx, db: DbSession
) -> s.SkillOut:
    return svc.update_skill(db, ctx, skill_id, body)


@router.get("/categories", response_model=Page[s.CategoryOut])
def list_categories(ctx: AdminCtx, db: DbSession, page: Paging) -> Page[s.CategoryOut]:
    return svc.list_categories(db, ctx, page)


@router.post("/categories", response_model=s.CategoryOut, status_code=201)
def create_category(body: s.CategoryIn, ctx: AdminCtx, db: DbSession) -> s.CategoryOut:
    return svc.create_category(db, ctx, body)


@router.patch("/categories/{category_id}", response_model=s.CategoryOut)
def patch_category(
    category_id: uuid.UUID, body: s.CategoryPatch, ctx: AdminCtx, db: DbSession
) -> s.CategoryOut:
    """Edit or deactivate (`is_active: false`). Inactive categories stay in history."""
    return svc.update_category(db, ctx, category_id, body)


@router.get("/technicians", response_model=Page[s.TechnicianOut])
def list_technicians(ctx: AdminCtx, db: DbSession, page: Paging) -> Page[s.TechnicianOut]:
    return svc.list_technicians(db, ctx, page)


@router.patch("/technicians/{technician_id}", response_model=s.TechnicianOut)
def patch_technician(
    technician_id: uuid.UUID, body: s.TechnicianPatch, ctx: AdminCtx, db: DbSession
) -> s.TechnicianOut:
    return svc.update_technician(db, ctx, technician_id, body)


@router.put("/technicians/{technician_id}/skills", response_model=s.TechnicianOut)
def put_technician_skills(
    technician_id: uuid.UUID, body: s.TechnicianSkillsIn, ctx: AdminCtx, db: DbSession
) -> s.TechnicianOut:
    return svc.set_technician_skills(db, ctx, technician_id, body)


@router.put("/technicians/{technician_id}/availability", response_model=s.TechnicianOut)
def put_technician_availability(
    technician_id: uuid.UUID, body: s.WorkingHours, ctx: AdminCtx, db: DbSession
) -> s.TechnicianOut:
    """Replace the weekly availability (local time of the org, SCHED-01)."""
    return svc.replace_technician_availability(db, ctx, technician_id, body)


@router.get("/technicians/{technician_id}/time-off", response_model=Page[sched.TimeOffOut])
def list_time_off(
    technician_id: uuid.UUID, ctx: AdminCtx, db: DbSession, page: Paging
) -> Page[sched.TimeOffOut]:
    return svc.list_time_off(db, ctx, technician_id, page)


@router.post(
    "/technicians/{technician_id}/time-off", response_model=sched.TimeOffOut, status_code=201
)
def create_time_off(
    technician_id: uuid.UUID, body: sched.TimeOffIn, ctx: AdminCtx, db: DbSession
) -> sched.TimeOffOut:
    """Vacation / sick leave as a UTC interval [start_at, end_at)."""
    return svc.create_time_off(db, ctx, technician_id, body)


@router.delete("/technicians/{technician_id}/time-off/{time_off_id}", status_code=204)
def delete_time_off(
    technician_id: uuid.UUID, time_off_id: uuid.UUID, ctx: AdminCtx, db: DbSession
) -> Response:
    svc.delete_time_off(db, ctx, technician_id, time_off_id)
    return Response(status_code=204)
