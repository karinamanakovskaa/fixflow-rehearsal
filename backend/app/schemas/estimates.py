"""Estimates (EST-01..06). Money is integer tyiyn; `*_display` fields are KGS text."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import EstimateStatus

_STRIP = ConfigDict(str_strip_whitespace=True)

# Upper bounds keep every product far below BIGINT and reject obvious typos.
MAX_MINUTES = 100_000
MAX_PRICE_TYIYN = 10_000_000_000  # 100 million KGS
MAX_QUANTITY = 1_000_000
MAX_LINES = 100


class EstimateLineIn(BaseModel):
    model_config = _STRIP

    inventory_item_id: uuid.UUID | None = Field(
        default=None, description="Optional link to a stock item of the same organization"
    )
    description: str = Field(min_length=1, max_length=200)
    quantity: int = Field(gt=0, le=MAX_QUANTITY, description="Integer, in the item's base unit")
    unit_price_tyiyn: int = Field(ge=0, le=MAX_PRICE_TYIYN)


class EstimateIn(BaseModel):
    """Content of a DRAFT estimate. Totals are computed by the server."""

    labor_minutes: int = Field(ge=0, le=MAX_MINUTES)
    labor_rate_tyiyn_per_hour: int = Field(ge=0, le=MAX_PRICE_TYIYN)
    lines: list[EstimateLineIn] = Field(default_factory=list, max_length=MAX_LINES)


class RejectIn(BaseModel):
    model_config = _STRIP

    reason: str = Field(min_length=3, max_length=1000)


class WithdrawIn(BaseModel):
    model_config = _STRIP

    reason: str = Field(min_length=3, max_length=1000)


class EstimateLineOut(BaseModel):
    id: uuid.UUID
    inventory_item_id: uuid.UUID | None
    description: str
    quantity: int
    unit_price_tyiyn: int
    line_total_tyiyn: int
    unit_price_display: str
    line_total_display: str


class EstimateOut(BaseModel):
    id: uuid.UUID
    request_id: uuid.UUID
    version: int
    status: EstimateStatus
    supersedes_id: uuid.UUID | None
    labor_minutes: int
    labor_rate_tyiyn_per_hour: int
    labor_total_tyiyn: int
    materials_total_tyiyn: int
    total_tyiyn: int
    currency: str = "KGS"
    labor_rate_display: str
    labor_total_display: str
    materials_total_display: str
    total_display: str
    lines: list[EstimateLineOut]
    created_by_name: str | None
    created_at: datetime
    submitted_at: datetime | None
    decided_by_user_id: uuid.UUID | None
    decided_by_name: str | None
    decided_at: datetime | None
    rejection_reason: str | None
