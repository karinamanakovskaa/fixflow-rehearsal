"""Org administration schemas (ORG-01..04)."""

import itertools
import uuid
import zoneinfo
from datetime import date, time

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import Role


class OrgSettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    timezone: str
    currency: str


class OrgSettingsPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("timezone")
    @classmethod
    def _valid_timezone(cls, value: str | None) -> str | None:
        if value is not None and value not in zoneinfo.available_timezones():
            raise ValueError("unknown IANA timezone")
        return value


class WorkingInterval(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    weekday: int = Field(ge=0, le=6, description="0 = Monday ... 6 = Sunday")
    start_time: time
    end_time: time

    @model_validator(mode="after")
    def _ordered(self) -> "WorkingInterval":
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class WorkingHours(BaseModel):
    """The whole weekly schedule. A weekday with no intervals is a day off."""

    intervals: list[WorkingInterval] = Field(max_length=7 * 6)

    @model_validator(mode="after")
    def _no_overlap(self) -> "WorkingHours":
        by_day: dict[int, list[WorkingInterval]] = {}
        for item in self.intervals:
            by_day.setdefault(item.weekday, []).append(item)
        for day, items in by_day.items():
            items.sort(key=lambda i: i.start_time)
            for prev, cur in itertools.pairwise(items):
                if cur.start_time < prev.end_time:
                    raise ValueError(f"intervals overlap on weekday {day}")
        self.intervals.sort(key=lambda i: (i.weekday, i.start_time))
        return self


class HolidayIn(BaseModel):
    day: date
    name: str = Field(min_length=1, max_length=120)


class HolidayOut(HolidayIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID


class MemberOut(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: Role
    is_active: bool
    technician_profile_id: uuid.UUID | None = None


class MemberCreate(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    full_name: str = Field(min_length=1, max_length=200)
    role: Role
    # Required only when the email does not belong to an existing user. An existing
    # account keeps its own password; one org's admin cannot change it.
    password: str | None = Field(default=None, min_length=8, max_length=256)


class MemberPatch(BaseModel):
    role: Role | None = None
    is_active: bool | None = None


class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class SkillPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    is_active: bool | None = None


class SkillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    is_active: bool


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=2000)
    default_duration_minutes: int = Field(ge=30, le=1440)
    required_skill_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)


class CategoryPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    default_duration_minutes: int | None = Field(default=None, ge=30, le=1440)
    required_skill_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    is_active: bool | None = None


class CategoryOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    default_duration_minutes: int
    is_active: bool
    required_skill_ids: list[uuid.UUID]


class TechnicianOut(BaseModel):
    id: uuid.UUID
    membership_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    notes: str
    is_active: bool
    skill_ids: list[uuid.UUID]
    # Weekly availability in the org timezone (SCHED-01); no intervals = never available.
    availability: list[WorkingInterval] = Field(default_factory=list)


class TechnicianPatch(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None


class TechnicianSkillsIn(BaseModel):
    skill_ids: list[uuid.UUID] = Field(max_length=50)
