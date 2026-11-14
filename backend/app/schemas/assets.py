"""Properties (serviced sites) and assets (equipment): ASSET-01..05."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AssetStatus, Priority, RequestStatus

_STRIP = ConfigDict(str_strip_whitespace=True)


class PropertyIn(BaseModel):
    model_config = _STRIP

    name: str = Field(min_length=1, max_length=200)
    address: str = Field(min_length=1, max_length=500)
    access_instructions: str = Field(default="", max_length=2000)
    customer_membership_id: uuid.UUID | None = Field(
        default=None, description="Membership (role CUSTOMER) of the customer who owns the site"
    )


class PropertyPatch(BaseModel):
    model_config = _STRIP

    name: str | None = Field(default=None, min_length=1, max_length=200)
    address: str | None = Field(default=None, min_length=1, max_length=500)
    access_instructions: str | None = Field(default=None, max_length=2000)
    customer_membership_id: uuid.UUID | None = None
    is_active: bool | None = None


class PropertyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    address: str
    access_instructions: str
    customer_membership_id: uuid.UUID | None
    is_active: bool
    created_at: datetime


class AssetIn(BaseModel):
    model_config = _STRIP

    property_id: uuid.UUID
    code: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._\-/]*$")
    name: str = Field(min_length=1, max_length=200)
    asset_type: str = Field(min_length=1, max_length=80)
    serial_number: str | None = Field(default=None, max_length=120)
    installed_on: date | None = None
    status: AssetStatus = Field(
        default=AssetStatus.ACTIVE, description="ACTIVE or OUT_OF_SERVICE; RETIRED via PATCH"
    )
    notes: str = Field(default="", max_length=5000)


class AssetPatch(BaseModel):
    model_config = _STRIP

    code: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._\-/]*$"
    )
    name: str | None = Field(default=None, min_length=1, max_length=200)
    asset_type: str | None = Field(default=None, min_length=1, max_length=80)
    serial_number: str | None = Field(default=None, max_length=120)
    installed_on: date | None = None
    notes: str | None = Field(default=None, max_length=5000)
    status: AssetStatus | None = None
    status_reason: str | None = Field(
        default=None, max_length=500, description="Why the status changes (kept in history)"
    )


class AssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    property_id: uuid.UUID
    code: str
    name: str
    asset_type: str
    serial_number: str | None
    installed_on: date | None
    status: AssetStatus
    notes: str
    created_at: datetime
    updated_at: datetime


class RequestBrief(BaseModel):
    id: uuid.UUID
    title: str
    status: RequestStatus
    priority: Priority
    created_at: datetime
    completed_at: datetime | None


class NextPlanned(BaseModel):
    plan_id: uuid.UUID
    title: str
    date: date


class AssetDetail(AssetOut):
    """Asset page (ASSET-05)."""

    property: PropertyOut
    open_requests: list[RequestBrief]
    last_completed: RequestBrief | None
    next_planned: NextPlanned | None


class AssetHistoryEntry(BaseModel):
    """One event of the asset's life (ASSET-04)."""

    id: uuid.UUID
    occurred_at: datetime
    event_type: str
    summary: str
    request_id: uuid.UUID | None
    request_title: str | None
    actor_user_id: uuid.UUID | None
    actor_name: str | None
