"""Preventive maintenance plans and their generation (PM-01..05)."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AssetStatus, PlanFrequency, Priority, RequestStatus

_STRIP = ConfigDict(str_strip_whitespace=True)


class PlanIn(BaseModel):
    model_config = _STRIP

    asset_id: uuid.UUID = Field(description="An ACTIVE asset of this organization")
    category_id: uuid.UUID = Field(description="An active service category")
    title: str = Field(min_length=5, max_length=120, description="Title of every generated request")
    description: str = Field(min_length=20, max_length=3000)
    priority: Priority = Priority.NORMAL
    first_date: date = Field(description="Date of the first occurrence (org-local date)")
    frequency: PlanFrequency


class PlanPatch(BaseModel):
    """Only these fields can change. Dates and frequency are fixed: create a new plan
    instead, so already generated occurrences keep their meaning."""

    model_config = _STRIP

    title: str | None = Field(default=None, min_length=5, max_length=120)
    description: str | None = Field(default=None, min_length=20, max_length=3000)
    priority: Priority | None = None
    is_active: bool | None = Field(
        default=None, description="false stops future generation; past requests stay"
    )


class PlanOut(BaseModel):
    id: uuid.UUID
    asset_id: uuid.UUID
    asset_code: str
    asset_name: str
    asset_status: AssetStatus
    category_id: uuid.UUID
    category_name: str
    title: str
    description: str
    priority: Priority
    first_date: date
    frequency: PlanFrequency
    is_active: bool
    next_occurrence: date | None = Field(
        description="First occurrence on or after today (org timezone); null when the plan "
        "is disabled or the asset is retired"
    )
    generated_count: int = Field(description="Requests generated from this plan so far")
    last_occurrence_date: date | None
    created_at: datetime
    updated_at: datetime


class PlanRequestItem(BaseModel):
    """A request generated from the plan (plan history, PM-05)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    occurrence_date: date
    title: str
    status: RequestStatus
    priority: Priority
    created_at: datetime
    completed_at: datetime | None


class GenerateIn(BaseModel):
    as_of: date | None = Field(
        default=None,
        description="Generate every occurrence up to this org-local date, inclusive. "
        "Default: today in the org timezone. At most 366 days ahead.",
    )


class SkippedPlan(BaseModel):
    plan_id: uuid.UUID
    reason: str = Field(description="ASSET_RETIRED or CATEGORY_INACTIVE")


class GenerateResult(BaseModel):
    as_of: date | None = Field(description="null when organizations used their own today")
    organizations: int = 0
    plans_checked: int = 0
    created: int = Field(default=0, description="New requests created by this run")
    already_existing: int = Field(
        default=0, description="Due occurrences that already had a request (not duplicated)"
    )
    skipped: list[SkippedPlan] = Field(default_factory=list)
    created_request_ids: list[uuid.UUID] = Field(default_factory=list)
