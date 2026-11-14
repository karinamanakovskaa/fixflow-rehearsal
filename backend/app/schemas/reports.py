"""Reports and dashboard (REPORT-01..06). All numbers are computed from the database."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.models.enums import AssignmentStatus, Priority, RequestStatus


class ReportPeriod(BaseModel):
    date_from: date = Field(description="First org-local day, inclusive")
    date_to: date = Field(description="Last org-local day, inclusive")
    days: int
    timezone: str = Field(description="IANA timezone of the organization; days are local")
    start_at: datetime = Field(description="UTC instant of local midnight of date_from")
    end_at: datetime = Field(description="UTC instant of local midnight after date_to")


class StatusCount(BaseModel):
    status: RequestStatus
    count: int


class PriorityCount(BaseModel):
    priority: Priority
    count: int


class CategoryCount(BaseModel):
    category_id: uuid.UUID
    category_name: str
    count: int


class UpcomingVisit(BaseModel):
    assignment_id: uuid.UUID
    request_id: uuid.UUID
    request_title: str
    technician_id: uuid.UUID
    technician_name: str
    start_at: datetime
    end_at: datetime
    status: AssignmentStatus


class UtilizationTotals(BaseModel):
    technicians: int = Field(description="Active technicians counted")
    scheduled_minutes: int
    available_minutes: int
    utilization_pct: float | None = Field(
        description="scheduled / available * 100, one decimal, NOT capped at 100; "
        "null when no minutes were available"
    )
    overloaded: bool = Field(description="More minutes scheduled than available")


class Dashboard(BaseModel):
    """REPORT-01. Status counts, open and overdue are the current state (filters apply,
    the period does not); completions and utilization are for the period."""

    period: ReportPeriod
    by_status: list[StatusCount]
    open_count: int
    overdue_count: int = Field(description="Open requests whose SLA deadline has passed")
    completed_in_period: int
    upcoming_visits: list[UpcomingVisit] = Field(description="Next 10 active visits from now")
    utilization: UtilizationTotals


class DailyPoint(BaseModel):
    date: date
    created: int = Field(description="Requests created on this local day")
    completed: int = Field(description="Requests completed on this local day")


class DailyReport(BaseModel):
    """REPORT-02: new vs completed per day + distribution of new requests."""

    period: ReportPeriod
    unit: str = Field(default="requests", description="Unit of every count in this report")
    days: list[DailyPoint]
    by_priority: list[PriorityCount] = Field(description="Requests created in the period")
    by_category: list[CategoryCount] = Field(description="Requests created in the period")


class TechnicianUtilization(BaseModel):
    technician_id: uuid.UUID
    name: str
    scheduled_minutes: int
    available_minutes: int
    utilization_pct: float | None
    overloaded: bool


class UtilizationReport(BaseModel):
    """REPORT-03. Paginated rows (sorted by name); `totals` cover ALL counted technicians."""

    period: ReportPeriod
    methodology: str
    totals: UtilizationTotals
    items: list[TechnicianUtilization]
    total: int
    limit: int
    offset: int


class CostsReport(BaseModel):
    """REPORT-04. Approved estimate amounts are approvals, not received payments."""

    period: ReportPeriod
    currency: str = "KGS"
    approved_estimates_count: int
    approved_estimates_total_tyiyn: int = Field(
        description="Sum of estimates approved (decided) in the period; not revenue"
    )
    approved_estimates_total_display: str = Field(description="The same amount as KGS text")
    materials_used_count: int
    materials_used_total_tyiyn: int = Field(
        description="Cost of materials written off in the period (unit price at use time)"
    )
    materials_used_total_display: str = Field(description="The same amount as KGS text")
