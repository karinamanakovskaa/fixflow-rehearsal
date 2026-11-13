"""SLA of a request (SLA-04) and the overdue queue (SLA-06)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import Priority, RequestStatus, SlaEventKind, SlaStatus


class SlaEventOut(BaseModel):
    kind: SlaEventKind
    at: datetime
    priority: Priority | None = None


class SlaOut(BaseModel):
    """Working-time clock of a request. Times are UTC; display in `timezone`."""

    status: SlaStatus
    final: bool = Field(description="True when the result is frozen (completed or canceled)")
    priority: Priority
    budget_seconds: int = Field(description="Working-time budget of the current priority")
    used_seconds: int
    remaining_seconds: int = Field(description="Negative when the deadline has passed")
    due_at: datetime | None = Field(
        description="Deadline; null while the clock is paused (estimate awaits approval)"
    )
    at_risk_at: datetime | None = Field(description="When at most 25% of the budget is left")
    paused: bool
    paused_since: datetime | None
    stopped_at: datetime | None
    escalated_at: datetime | None = Field(description="First overdue escalation (staff only)")
    timezone: str
    events: list[SlaEventOut] = Field(
        default_factory=list, description="History of the clock (staff only)"
    )


class OverdueItem(BaseModel):
    id: uuid.UUID
    title: str
    status: RequestStatus
    priority: Priority
    property_name: str
    technician_name: str | None
    due_at: datetime
    paused: bool
    escalated_at: datetime | None


class ScanResult(BaseModel):
    organizations: int = 0
    checked: int = 0
    overdue: int = 0
    escalated: int = 0
