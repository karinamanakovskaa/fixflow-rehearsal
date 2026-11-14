"""Assignments, candidates and schedules (SCHED-01..07, LIFE-02/03)."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

from app.models.enums import RequestStatus
from app.schemas.requests import VisitAnswer


class AssignIn(BaseModel):
    """TRIAGED -> SCHEDULED: the visit [start_at, end_at) in UTC (any offset is accepted
    and converted; a time without an offset is rejected with 422)."""

    technician_id: uuid.UUID
    start_at: AwareDatetime
    end_at: AwareDatetime


class RescheduleIn(AssignIn):
    """Move the visit to another time and/or technician (SCHEDULED or ACCEPTED).
    The reason is mandatory: it is shown to the technician and kept in history."""

    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class Rejection(BaseModel):
    """Why a technician cannot take the visit. The same codes are used by the assignment
    endpoint (as the error) and by the candidate list (per technician)."""

    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class Load(BaseModel):
    """Active visits of the technician on the local day / week of the requested slot."""

    day: date
    visits_day: int
    minutes_day: int
    visits_week: int
    minutes_week: int


class CandidateOut(BaseModel):
    technician_id: uuid.UUID
    full_name: str
    is_active: bool
    skill_names: list[str]
    missing_skills: list[str]
    time_checked: bool = Field(
        description="False when no start_at/end_at was given: only skills and activity were checked"
    )
    eligible: bool
    rejections: list[Rejection]
    load: Load


class TimeOffIn(BaseModel):
    start_at: AwareDatetime
    end_at: AwareDatetime
    reason: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def _after_start(self) -> "TimeOffIn":
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class TimeOffOut(BaseModel):
    id: uuid.UUID
    technician_id: uuid.UUID
    start_at: datetime
    end_at: datetime
    reason: str


class ScheduleWindow(BaseModel):
    """One availability interval on a concrete day, as UTC instants."""

    day: date
    start_at: datetime
    end_at: datetime


class ScheduleAssignment(BaseModel):
    id: uuid.UUID
    request_id: uuid.UUID
    request_title: str
    request_status: RequestStatus
    status: str
    is_active: bool
    start_at: datetime
    end_at: datetime
    timezone: str
    conflicts: list[str] = Field(
        description="OUTSIDE_AVAILABILITY, TIME_OFF, TECHNICIAN_INACTIVE, OVERLAP "
        "(active visits only)"
    )
    # Phase 14: the customer's answer to this visit (null = no answer yet).
    customer_response: VisitAnswer | None = None


class TechnicianSchedule(BaseModel):
    technician_id: uuid.UUID
    full_name: str
    is_active: bool
    availability: list[ScheduleWindow]
    time_off: list[TimeOffOut]
    assignments: list[ScheduleAssignment]
    has_conflicts: bool


class ScheduleOut(BaseModel):
    view: Literal["day", "week"]
    timezone: str
    days: list[date]
    start_at: datetime
    end_at: datetime
    technicians: list[TechnicianSchedule]


SlotReason = Literal[
    "IN_PREFERRED_WINDOW",
    "OUTSIDE_PREFERRED_WINDOW",
    "NO_PREFERRED_WINDOW",
    "BEFORE_SLA_DUE",
    "AFTER_SLA_DUE",
    "NO_SLA_DUE",
    "LEAST_LOADED",
    "EARLIEST",
]


class SlotSuggestion(BaseModel):
    """One suggested visit (Smart Slot Finder). Book it with the normal
    `POST /requests/{id}/assignment` using `technician_id`, `start_at`, `end_at`."""

    technician_id: uuid.UUID
    technician_name: str
    start_at: datetime
    end_at: datetime
    in_preferred_window: bool | None = Field(
        description="The whole visit is inside the customer's preferred window; "
        "null when the customer gave none"
    )
    sla_margin_minutes: int | None = Field(
        description="Clock minutes from the visit end to the SLA deadline (negative = after "
        "it); null when the request has no running SLA deadline"
    )
    load_minutes_day: int = Field(description="Minutes of active visits that local day")
    available_minutes_day: int = Field(description="Availability minutes that local day")
    reasons: list[SlotReason] = Field(description="Machine-readable explanation of the rank")


class SlotSuggestionsOut(BaseModel):
    """Up to 3 suggestions, best first, at most one per technician while possible."""

    items: list[SlotSuggestion]
    duration_minutes: int = Field(description="Default duration of the request category")
    timezone: str
    searched_from: datetime
    searched_to: datetime
    ranking: list[str] = Field(description="Ranking rules, most important first")
