"""Service requests: creation, lists, details, triage, transitions (REQ, LIFE, COMM-07)."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import (
    AssetStatus,
    NoteVisibility,
    Priority,
    RequestStatus,
    SlaStatus,
    VisitResponse,
)
from app.schemas.files import FileOut
from app.schemas.sla import SlaOut

_STRIP = ConfigDict(str_strip_whitespace=True)


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


class CategoryPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str
    default_duration_minutes: int


class RequestCreate(BaseModel):
    """REQ-01/REQ-02. Lengths are checked after trimming spaces."""

    model_config = _STRIP

    title: str = Field(min_length=5, max_length=120)
    description: str = Field(min_length=20, max_length=3000)
    category_id: uuid.UUID
    property_id: uuid.UUID
    asset_id: uuid.UUID | None = None
    priority: Priority = Priority.NORMAL
    preferred_start_at: AwareDatetime | None = None
    preferred_end_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _window_order(self) -> "RequestCreate":
        start, end = self.preferred_start_at, self.preferred_end_at
        if start is not None and end is not None and end <= start:
            raise ValueError("preferred_end_at must be after preferred_start_at")
        return self


class Ref(BaseModel):
    id: uuid.UUID
    name: str


class PropertyRef(BaseModel):
    id: uuid.UUID
    name: str
    address: str


class PropertyDetailRef(PropertyRef):
    access_instructions: str


class AssetRef(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    asset_type: str
    status: AssetStatus


class VisitAnswer(BaseModel):
    """Phase 14: the customer's answer to one visit (an assignment)."""

    response: VisitResponse
    responded_at: datetime
    # CANNOT_ATTEND only: the new window the customer asks for.
    window_start_at: datetime | None = None
    window_end_at: datetime | None = None
    comment: str | None = None


class AssignmentRef(BaseModel):
    id: uuid.UUID
    technician_id: uuid.UUID
    technician_name: str
    start_at: datetime
    end_at: datetime
    status: str
    # LIFE-05: the assigned technician already added a photo during this visit, so the
    # completion photo rule is met (the same check the server runs on COMPLETED).
    has_completion_photo: bool
    # Phase 14: null = the customer has not answered this visit yet.
    customer_response: VisitAnswer | None = None


class VisitResponseIn(BaseModel):
    """Phase 14: the customer confirms the planned visit or asks for another time."""

    model_config = _STRIP

    assignment_id: uuid.UUID = Field(
        description="The visit the customer saw. If it was moved or removed meanwhile -> 409 "
        "VISIT_CHANGED"
    )
    response: VisitResponse
    preferred_start_at: AwareDatetime | None = Field(
        default=None, description="Required for CANNOT_ATTEND: start of the new window"
    )
    preferred_end_at: AwareDatetime | None = Field(
        default=None, description="Required for CANNOT_ATTEND: end of the new window"
    )
    comment: str | None = Field(default=None, max_length=1000)
    client_command_id: uuid.UUID = Field(
        description="Client-generated id (required). A retry with the same id and payload "
        "returns the original result; another payload -> 409 IDEMPOTENCY_KEY_REUSED"
    )

    _clean = field_validator("comment")(_blank_to_none)

    @model_validator(mode="after")
    def _window(self) -> "VisitResponseIn":
        start, end = self.preferred_start_at, self.preferred_end_at
        if self.response == VisitResponse.CONFIRMED:
            if start is not None or end is not None:
                raise ValueError("a confirmation has no new window")
            return self
        if start is None or end is None:
            raise ValueError("CANNOT_ATTEND needs preferred_start_at and preferred_end_at")
        if end <= start:
            raise ValueError("preferred_end_at must be after preferred_start_at")
        return self


class RequestListItem(BaseModel):
    id: uuid.UUID
    title: str
    status: RequestStatus
    priority: Priority
    category: Ref
    property: PropertyRef
    asset: AssetRef | None
    technician_name: str | None
    # Phase 14: the active visit (if any) and the customer's answer to it.
    visit_start_at: datetime | None = None
    visit_end_at: datetime | None = None
    visit_response: VisitAnswer | None = None
    duplicate_of_id: uuid.UUID | None
    sla_status: SlaStatus
    sla_due_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AllowedAction(BaseModel):
    """An action the *current* user may perform now (LIFE-09). The server re-checks."""

    action: Literal[
        "transition",
        "assign",
        "reschedule",
        "triage",
        "mark_duplicate",
        "add_triage_note",
        "add_note",
        "use_material",
        "decide_estimate",
        "respond_visit",
        "rate",
    ]
    to_status: RequestStatus | None = None
    reason_required: bool = False
    note_required: bool = False
    photo_required: bool = False


class FeedbackIn(BaseModel):
    """WEB-02: the customer's rating of a closed request (1-5 stars, optional comment)."""

    model_config = _STRIP

    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


class FeedbackOut(BaseModel):
    rating: int
    comment: str
    created_at: datetime


class TimelineEntry(BaseModel):
    at: datetime
    kind: str
    actor_name: str | None
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


class RequestDetail(BaseModel):
    """REQ-05. Fields of later phases are present but empty until then."""

    id: uuid.UUID
    organization: Ref
    author: Ref | None
    customer_membership_id: uuid.UUID | None
    title: str
    description: str
    status: RequestStatus
    priority: Priority
    category: Ref
    property: PropertyDetailRef
    asset: AssetRef | None
    preferred_start_at: datetime | None
    preferred_end_at: datetime | None
    duplicate_of: Ref | None
    current_assignment: AssignmentRef | None
    # The latest COMPLETED visit, given only when there is no active one (finished requests
    # still show who came and when).
    last_visit: AssignmentRef | None = None
    # Dispatcher/admin only: the next working slot in the org calendar (30-minute grid,
    # weekends and holidays skipped) used as the default start of a new visit.
    default_visit_start: datetime | None = None
    completed_at: datetime | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # TODO(phase 5): estimate, materials.
    estimate: dict[str, Any] | None = None
    sla: SlaOut
    materials: list[dict[str, Any]] = Field(default_factory=list)
    attachments: list[FileOut] = Field(default_factory=list)
    feedback: FeedbackOut | None = None
    allowed_actions: list[AllowedAction]
    timeline: list[TimelineEntry]


class TransitionIn(BaseModel):
    to_status: RequestStatus
    reason: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=5000)
    expected_status: RequestStatus | None = Field(
        default=None,
        description="Status the client saw. If the request has moved on meanwhile -> 409.",
    )
    feedback: FeedbackIn | None = Field(
        default=None,
        description="Only when the customer closes a COMPLETED request: an optional rating "
        "saved in the same transaction as the close",
    )

    _clean = field_validator("reason", "note")(_blank_to_none)


class TriageIn(BaseModel):
    """REQ-03: change category and/or priority; a reason is mandatory."""

    model_config = _STRIP

    category_id: uuid.UUID | None = None
    priority: Priority | None = None
    reason: str = Field(min_length=3, max_length=1000)

    @model_validator(mode="after")
    def _something_to_change(self) -> "TriageIn":
        if self.category_id is None and self.priority is None:
            raise ValueError("give category_id and/or priority")
        return self


class DuplicateIn(BaseModel):
    model_config = _STRIP

    duplicate_of_id: uuid.UUID
    reason: str | None = Field(default=None, max_length=1000)


class TriageNoteIn(BaseModel):
    model_config = _STRIP

    body: str = Field(min_length=1, max_length=5000)
    client_command_id: uuid.UUID = Field(
        description="Client-generated id; a retry with the same id returns the same note"
    )


class NoteIn(BaseModel):
    """COMM-01/02: an immutable note. Customers may only add PUBLIC notes."""

    model_config = _STRIP

    body: str = Field(min_length=1, max_length=5000)
    visibility: NoteVisibility = NoteVisibility.PUBLIC
    client_command_id: uuid.UUID = Field(
        description="Client-generated id (required). A retry with the same id and the same "
        "content returns the original note; other content -> 409 IDEMPOTENCY_KEY_REUSED"
    )
    attachment_ids: list[uuid.UUID] = Field(
        default_factory=list,
        max_length=3,
        description="Files uploaded before with kind=NOTE to this request by the same user",
    )


class NoteOut(BaseModel):
    id: uuid.UUID
    request_id: uuid.UUID
    kind: str
    visibility: NoteVisibility
    body: str
    author_user_id: uuid.UUID
    author_name: str | None = None
    created_at: datetime
    attachments: list[FileOut] = Field(default_factory=list)


RequestSort = Literal[
    "created_at",
    "-created_at",
    "updated_at",
    "-updated_at",
    "priority",
    "-priority",
    "sla_due_at",
    "-sla_due_at",
]

# Phase 14 list filter: the customer's answer to the active visit. NONE = there is an
# active visit and the customer has not answered it yet.
VisitResponseFilter = Literal["CONFIRMED", "CANNOT_ATTEND", "NONE"]
