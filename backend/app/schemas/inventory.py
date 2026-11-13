"""Inventory items, restocks and material usage (INV-01..06).

Quantities are integers in the item's base unit (piece, metre, litre, ...): see
docs/PRODUCT_DECISIONS.md. Prices are integer tyiyn.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

_STRIP = ConfigDict(str_strip_whitespace=True)

MAX_QUANTITY = 1_000_000
MAX_PRICE_TYIYN = 10_000_000_000  # 100 million KGS


class ItemCreate(BaseModel):
    model_config = _STRIP

    code: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    name: str = Field(min_length=1, max_length=200)
    unit: str = Field(min_length=1, max_length=16, description="Base unit, e.g. pcs, m, l")
    reorder_threshold: int = Field(default=0, ge=0, le=MAX_QUANTITY)
    unit_price_tyiyn: int = Field(ge=0, le=MAX_PRICE_TYIYN)
    initial_quantity: int = Field(
        default=0, ge=0, le=MAX_QUANTITY, description="Recorded as a restock 'Initial stock'"
    )


class ItemUpdate(BaseModel):
    """Stock level is never edited directly: use restocks (in) and material usage (out)."""

    model_config = _STRIP

    name: str | None = Field(default=None, min_length=1, max_length=200)
    unit: str | None = Field(default=None, min_length=1, max_length=16)
    reorder_threshold: int | None = Field(default=None, ge=0, le=MAX_QUANTITY)
    unit_price_tyiyn: int | None = Field(default=None, ge=0, le=MAX_PRICE_TYIYN)
    is_active: bool | None = None

    @model_validator(mode="after")
    def _something_to_change(self) -> "ItemUpdate":
        if not self.model_fields_set:
            raise ValueError("give at least one field to change")
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class ItemOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    unit: str
    on_hand: int
    reorder_threshold: int
    is_low_stock: bool
    unit_price_tyiyn: int
    unit_price_display: str
    is_active: bool
    updated_at: datetime


class RestockIn(BaseModel):
    model_config = _STRIP

    quantity: int = Field(gt=0, le=MAX_QUANTITY)
    reason: str = Field(min_length=3, max_length=200)


class RestockOut(BaseModel):
    id: uuid.UUID
    item_id: uuid.UUID
    quantity: int
    reason: str
    created_by_user_id: uuid.UUID
    created_by_name: str | None
    created_at: datetime
    on_hand_after: int | None = None


class MaterialUseIn(BaseModel):
    item_id: uuid.UUID
    quantity: int = Field(gt=0, le=MAX_QUANTITY, description="Integer, in the item's base unit")
    client_command_id: uuid.UUID = Field(
        description="Client-generated id (required). A retry with the same id never writes "
        "off a second time; other content with the same id -> 409 IDEMPOTENCY_KEY_REUSED"
    )


class MaterialUsageOut(BaseModel):
    id: uuid.UUID
    request_id: uuid.UUID
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit: str
    technician_id: uuid.UUID
    quantity: int
    unit_price_tyiyn: int
    total_tyiyn: int
    unit_price_display: str
    total_display: str
    created_by_name: str | None
    created_at: datetime
    on_hand_after: int | None = Field(
        default=None, description="Stock right after this write-off (only in the command reply)"
    )
