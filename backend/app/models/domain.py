"""Operational tables: properties, assets, requests, assignments, estimates, inventory,
maintenance plans, notes, files, notifications, feedback, idempotency keys.

Business logic for these tables arrives in phases 3-6; the schema and its invariants
(composite org FKs, CHECKs, UNIQUE and EXCLUDE constraints) are defined here.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    Base,
    OrgScopedMixin,
    enum_check,
    in_check,
    optional_uuid_col,
    org_fk,
    org_unique,
    uuid_col,
)
from app.models.enums import (
    ACTIVE_ASSIGNMENT_STATUSES,
    AssetStatus,
    AssignmentStatus,
    EstimateStatus,
    FileKind,
    NoteVisibility,
    PlanFrequency,
    Priority,
    RequestStatus,
    SlaEventKind,
    SlaStatus,
    VisitResponse,
)


def _user_fk(*, nullable: bool = False, index: bool = False) -> Mapped[Any]:
    """Actor reference (who did it). Users are global, so a plain FK."""
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=nullable, index=index)


class Property(OrgScopedMixin, Base):
    """A serviced site (ASSET-01). Optionally owned by a customer membership."""

    __tablename__ = "properties"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    access_instructions: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    customer_membership_id: Mapped[uuid.UUID | None] = optional_uuid_col(index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (org_unique(), org_fk("customer_membership_id", "organization_memberships"))


class Asset(OrgScopedMixin, Base):
    """Equipment on a property (ASSET-02). Code is unique inside the org."""

    __tablename__ = "assets"

    property_id: Mapped[uuid.UUID] = uuid_col(index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    asset_type: Mapped[str] = mapped_column(String(80), nullable=False)
    serial_number: Mapped[str | None] = mapped_column(String(120))
    installed_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=AssetStatus.ACTIVE.value
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, server_default="")

    __table_args__ = (
        org_unique(),
        UniqueConstraint("organization_id", "code"),
        org_fk("property_id", "properties"),
        enum_check("status", AssetStatus),
    )


class MaintenancePlan(OrgScopedMixin, Base):
    """Preventive maintenance for an asset (PM-01)."""

    __tablename__ = "maintenance_plans"

    asset_id: Mapped[uuid.UUID] = uuid_col(index=True)
    category_id: Mapped[uuid.UUID] = uuid_col()
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(8), nullable=False)
    first_date: Mapped[date] = mapped_column(Date, nullable=False)
    frequency: Mapped[str] = mapped_column(String(8), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_by_user_id: Mapped[uuid.UUID] = _user_fk()

    __table_args__ = (
        org_unique(),
        org_fk("asset_id", "assets"),
        org_fk("category_id", "service_categories"),
        enum_check("priority", Priority),
        enum_check("frequency", PlanFrequency),
        # Same limits as service_requests: a generated request always passes its CHECKs.
        CheckConstraint("char_length(title) BETWEEN 5 AND 120", name="title_length"),
        CheckConstraint("char_length(description) BETWEEN 20 AND 3000", name="description_length"),
    )


class ServiceRequest(OrgScopedMixin, Base):
    """A work request (REQ-01) and its current lifecycle state (LIFE-01)."""

    __tablename__ = "service_requests"

    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category_id: Mapped[uuid.UUID] = uuid_col(index=True)
    property_id: Mapped[uuid.UUID] = uuid_col(index=True)
    asset_id: Mapped[uuid.UUID | None] = optional_uuid_col(index=True)
    priority: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=RequestStatus.SUBMITTED.value
    )
    # The customer the request belongs to. A request generated by a PM plan belongs to the
    # owner of the asset's property, or to nobody (NULL) if the property has no owner.
    customer_membership_id: Mapped[uuid.UUID | None] = optional_uuid_col(index=True)
    created_by_user_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    preferred_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    preferred_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duplicate_of_id: Mapped[uuid.UUID | None] = optional_uuid_col()
    maintenance_plan_id: Mapped[uuid.UUID | None] = optional_uuid_col()
    occurrence_date: Mapped[date | None] = mapped_column(Date)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # SLA cache (SLA-04), written only by `services/sla.py` from `sla_events` and the org
    # calendar. It lets SQL filter and sort by deadline; see `domain/sla.py` for meanings.
    sla_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sla_at_risk_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sla_paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sla_stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Result frozen at completion / cancellation (SLA-05); cleared when reopened.
    sla_final_status: Mapped[str | None] = mapped_column(String(10))
    sla_final_remaining_seconds: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        org_unique(),
        enum_check("sla_final_status", SlaStatus),
        org_fk("category_id", "service_categories"),
        org_fk("property_id", "properties"),
        org_fk("asset_id", "assets"),
        org_fk("customer_membership_id", "organization_memberships"),
        org_fk("duplicate_of_id", "service_requests"),
        org_fk("maintenance_plan_id", "maintenance_plans"),
        enum_check("priority", Priority),
        enum_check("status", RequestStatus),
        CheckConstraint("char_length(title) BETWEEN 5 AND 120", name="title_length"),
        CheckConstraint("char_length(description) BETWEEN 20 AND 3000", name="description_length"),
        CheckConstraint(
            "preferred_end_at IS NULL OR preferred_start_at IS NULL "
            "OR preferred_end_at > preferred_start_at",
            name="preferred_window_order",
        ),
        CheckConstraint(
            "(maintenance_plan_id IS NULL) = (occurrence_date IS NULL)",
            name="plan_occurrence_together",
        ),
        CheckConstraint("duplicate_of_id IS NULL OR duplicate_of_id <> id", name="not_self_dup"),
        # PM-03: one request per plan occurrence, even under concurrent generation.
        UniqueConstraint("maintenance_plan_id", "occurrence_date"),
        Index("ix_service_requests_org_status", "organization_id", "status"),
        Index("ix_service_requests_org_created", "organization_id", "created_at"),
        # Filters and sorting of request lists (REQ-04, API-07).
        Index("ix_service_requests_org_priority", "organization_id", "priority"),
        Index(
            "ix_service_requests_org_customer_created",
            "organization_id",
            "customer_membership_id",
            "created_at",
        ),
        Index("ix_service_requests_org_property", "organization_id", "property_id"),
        Index("ix_service_requests_org_category", "organization_id", "category_id"),
        Index("ix_service_requests_org_sla_due", "organization_id", "sla_due_at"),
        Index("ix_service_requests_org_completed", "organization_id", "completed_at"),
    )


class RequestStatusHistory(OrgScopedMixin, Base):
    """Every lifecycle transition (DATA-02, LIFE-08)."""

    __tablename__ = "request_status_history"

    request_id: Mapped[uuid.UUID] = uuid_col(index=True)
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    reason: Mapped[str | None] = mapped_column(Text)
    # Resolution note (BLOCKED -> IN_PROGRESS, LIFE-04).
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        org_unique(),
        org_fk("request_id", "service_requests"),
        enum_check("to_status", RequestStatus),
        Index("ix_request_status_history_request_created", "request_id", "created_at"),
    )


class SlaEvent(OrgScopedMixin, Base):
    """What happened to the SLA clock of a request (SLA-03). Append-only (trigger, 0007).

    The SLA state is always recomputed from these rows and the org calendar; `seq` keeps
    the order of events written in the same transaction (same `now()`).
    """

    __tablename__ = "sla_events"

    seq: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False)
    request_id: Mapped[uuid.UUID] = uuid_col()
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # New priority for STARTED and PRIORITY_CHANGED, otherwise NULL.
    priority: Mapped[str | None] = mapped_column(String(8))
    actor_user_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )

    __table_args__ = (
        org_unique(),
        org_fk("request_id", "service_requests"),
        enum_check("kind", SlaEventKind),
        enum_check("priority", Priority),
        CheckConstraint(
            "(kind IN ('STARTED', 'PRIORITY_CHANGED')) = (priority IS NOT NULL)",
            name="priority_with_kind",
        ),
        Index("ix_sla_events_request_order", "request_id", "occurred_at", "seq"),
    )


class SlaEscalation(OrgScopedMixin, Base):
    """The first time a request went overdue (SLA-06). UNIQUE per request: repeated or
    concurrent `sla-scan` runs cannot escalate the same request twice."""

    __tablename__ = "sla_escalations"

    request_id: Mapped[uuid.UUID] = uuid_col()
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    priority: Mapped[str] = mapped_column(String(8), nullable=False)

    __table_args__ = (
        org_unique(),
        UniqueConstraint("organization_id", "request_id"),
        org_fk("request_id", "service_requests"),
        enum_check("priority", Priority),
    )


class AssetServiceHistory(OrgScopedMixin, Base):
    """Asset history entry (ASSET-04): what happened to the asset and in which request."""

    __tablename__ = "asset_service_history"

    asset_id: Mapped[uuid.UUID] = uuid_col(index=True)
    request_id: Mapped[uuid.UUID | None] = optional_uuid_col()
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    actor_user_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        org_unique(),
        org_fk("asset_id", "assets"),
        org_fk("request_id", "service_requests"),
        Index("ix_asset_service_history_asset_occurred", "asset_id", "occurred_at"),
    )


# No answer: everything empty. CONFIRMED: no window. CANNOT_ATTEND: a valid new window.
CUSTOMER_RESPONSE_SHAPE = (
    "(customer_response IS NULL AND customer_response_at IS NULL"
    " AND customer_window_start_at IS NULL AND customer_window_end_at IS NULL)"
    " OR (customer_response = 'CONFIRMED' AND customer_response_at IS NOT NULL"
    " AND customer_window_start_at IS NULL AND customer_window_end_at IS NULL)"
    " OR (customer_response = 'CANNOT_ATTEND' AND customer_response_at IS NOT NULL"
    " AND customer_window_start_at IS NOT NULL"
    " AND customer_window_end_at > customer_window_start_at)"
)


class Assignment(OrgScopedMixin, Base):
    """A technician visit [start_at, end_at) for a request (SCHED-02/03)."""

    __tablename__ = "assignments"

    request_id: Mapped[uuid.UUID] = uuid_col(index=True)
    technician_id: Mapped[uuid.UUID] = uuid_col(index=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Org timezone at the moment of scheduling (DATA-03: keep time context of future visits).
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=AssignmentStatus.SCHEDULED.value
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        Computed(
            "status IN (" + ", ".join(f"'{s.value}'" for s in ACTIVE_ASSIGNMENT_STATUSES) + ")",
            persisted=True,
        ),
    )
    assigned_by_user_id: Mapped[uuid.UUID] = _user_fk()
    ended_reason: Mapped[str | None] = mapped_column(Text)
    # Phase 14: the customer's answer to this visit. It lives on the assignment row, so a
    # rescheduled visit (always a new row) starts without an answer.
    customer_response: Mapped[str | None] = mapped_column(String(16))
    customer_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    customer_response_comment: Mapped[str | None] = mapped_column(Text)
    customer_window_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    customer_window_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        org_unique(),
        org_fk("request_id", "service_requests"),
        org_fk("technician_id", "technician_profiles"),
        enum_check("status", AssignmentStatus),
        enum_check("customer_response", VisitResponse),
        CheckConstraint(CUSTOMER_RESPONSE_SHAPE, name="customer_response_shape"),
        CheckConstraint("end_at >= start_at + interval '30 minutes'", name="min_duration"),
        # SCHED-03/04: active visits of one technician never overlap; '[)' lets 11-12 and
        # 12-13 coexist. Concurrent conflicting inserts: the loser gets an IntegrityError.
        ExcludeConstraint(
            ("technician_id", "="),
            (text("tstzrange(start_at, end_at, '[)')"), "&&"),
            where=text("is_active"),
            using="gist",
            name="ex_assignments_no_overlap",
        ),
        Index("ix_assignments_org_start", "organization_id", "start_at"),
        Index("ix_assignments_technician_start", "technician_id", "start_at"),
        Index("ix_assignments_request_active", "request_id", postgresql_where=text("is_active")),
        Index(
            "ix_assignments_org_response_active",
            "organization_id",
            "customer_response",
            postgresql_where=text("is_active"),
        ),
    )


class Estimate(OrgScopedMixin, Base):
    """One estimate version for a request (EST-01/02). Money in tyiyn (BIGINT)."""

    __tablename__ = "estimates"

    request_id: Mapped[uuid.UUID] = uuid_col(index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=EstimateStatus.DRAFT.value
    )
    labor_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    labor_rate_tyiyn_per_hour: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default="0"
    )
    labor_total_tyiyn: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    materials_total_tyiyn: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default="0"
    )
    total_tyiyn: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    supersedes_id: Mapped[uuid.UUID | None] = optional_uuid_col()
    created_by_user_id: Mapped[uuid.UUID] = _user_fk()
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by_user_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        org_unique(),
        UniqueConstraint("request_id", "version"),
        org_fk("request_id", "service_requests"),
        org_fk("supersedes_id", "estimates"),
        enum_check("status", EstimateStatus),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "labor_minutes >= 0 AND labor_rate_tyiyn_per_hour >= 0 AND labor_total_tyiyn >= 0 "
            "AND materials_total_tyiyn >= 0 AND total_tyiyn >= 0",
            name="money_non_negative",
        ),
        CheckConstraint(
            "total_tyiyn = labor_total_tyiyn + materials_total_tyiyn", name="total_is_sum"
        ),
        Index("ix_estimates_org_decided", "organization_id", "decided_at"),
        # One draft and one "current sent" version per request (migration 0005). The
        # trigger `estimates_guard_sent` (0005) makes a submitted estimate immutable.
        Index(
            "uq_estimates_one_draft_per_request",
            "request_id",
            unique=True,
            postgresql_where=text("status = 'DRAFT'"),
        ),
        Index(
            "uq_estimates_one_current_per_request",
            "request_id",
            unique=True,
            postgresql_where=text("status IN ('AWAITING_APPROVAL', 'APPROVED', 'REJECTED')"),
        ),
    )


class InventoryItem(OrgScopedMixin, Base):
    """Stock item (INV-01). `on_hand` can never go negative (INV-02/04)."""

    __tablename__ = "inventory_items"

    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    on_hand: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    reorder_threshold: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    unit_price_tyiyn: Mapped[int] = mapped_column(BigInteger, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (
        org_unique(),
        UniqueConstraint("organization_id", "code"),
        CheckConstraint("on_hand >= 0", name="on_hand_non_negative"),
        CheckConstraint("reorder_threshold >= 0", name="threshold_non_negative"),
        CheckConstraint("unit_price_tyiyn >= 0", name="price_non_negative"),
    )


class EstimateLine(OrgScopedMixin, Base):
    """Material line of an estimate: quantity x unit price = line total (EST-01)."""

    __tablename__ = "estimate_lines"

    estimate_id: Mapped[uuid.UUID] = uuid_col(index=True)
    inventory_item_id: Mapped[uuid.UUID | None] = optional_uuid_col()
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_tyiyn: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total_tyiyn: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (
        org_unique(),
        org_fk("estimate_id", "estimates"),
        org_fk("inventory_item_id", "inventory_items"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price_tyiyn >= 0", name="price_non_negative"),
        CheckConstraint(
            "line_total_tyiyn = quantity * unit_price_tyiyn", name="line_total_is_product"
        ),
    )


class InventoryRestock(OrgScopedMixin, Base):
    """Stock replenishment record (INV-02): quantity, reason, author, time."""

    __tablename__ = "inventory_restocks"

    item_id: Mapped[uuid.UUID] = uuid_col(index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(200), nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = _user_fk()

    __table_args__ = (
        org_unique(),
        org_fk("item_id", "inventory_items"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )


class MaterialUsage(OrgScopedMixin, Base):
    """Material written off to a request (INV-03/05). Price is a snapshot at use time.

    `client_command_id` makes the write-off idempotent across retries (API-04).
    """

    __tablename__ = "material_usages"

    request_id: Mapped[uuid.UUID] = uuid_col(index=True)
    item_id: Mapped[uuid.UUID] = uuid_col(index=True)
    technician_id: Mapped[uuid.UUID] = uuid_col()
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_tyiyn: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_tyiyn: Mapped[int] = mapped_column(BigInteger, nullable=False)
    client_command_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = _user_fk()

    __table_args__ = (
        org_unique(),
        UniqueConstraint("organization_id", "client_command_id"),
        org_fk("request_id", "service_requests"),
        org_fk("item_id", "inventory_items"),
        org_fk("technician_id", "technician_profiles"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price_tyiyn >= 0", name="price_non_negative"),
        CheckConstraint("total_tyiyn = quantity * unit_price_tyiyn", name="total_is_product"),
        Index("ix_material_usages_org_created", "organization_id", "created_at"),
    )


class WorkNote(OrgScopedMixin, Base):
    """Immutable note on a request (COMM-01/02). Idempotent by client command id."""

    __tablename__ = "work_notes"

    request_id: Mapped[uuid.UUID] = uuid_col(index=True)
    author_user_id: Mapped[uuid.UUID] = _user_fk()
    visibility: Mapped[str] = mapped_column(String(8), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False, server_default="NOTE")
    body: Mapped[str] = mapped_column(Text, nullable=False)
    client_command_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        org_unique(),
        UniqueConstraint("organization_id", "client_command_id"),
        org_fk("request_id", "service_requests"),
        enum_check("visibility", NoteVisibility),
        CheckConstraint("char_length(body) BETWEEN 1 AND 5000", name="body_length"),
    )


class EvidenceFile(OrgScopedMixin, Base):
    """An uploaded image (COMM-05). Stored under /data/uploads/<org_id>/<storage_name>."""

    __tablename__ = "evidence_files"

    request_id: Mapped[uuid.UUID] = uuid_col(index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    note_id: Mapped[uuid.UUID | None] = optional_uuid_col()
    uploaded_by_user_id: Mapped[uuid.UUID] = _user_fk()
    storage_name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False, server_default="")
    content_type: Mapped[str] = mapped_column(String(32), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    client_command_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        org_unique(),
        UniqueConstraint("organization_id", "client_command_id"),
        org_fk("request_id", "service_requests"),
        org_fk("note_id", "work_notes"),
        enum_check("kind", FileKind),
        Index("ix_evidence_files_request_kind", "organization_id", "request_id", "kind"),
        in_check("content_type", ["image/jpeg", "image/png", "image/webp"], "content_type_valid"),
        CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760", name="size_limit"),
        CheckConstraint("width > 0 AND height > 0", name="dimensions_positive"),
    )


class Notification(OrgScopedMixin, Base):
    """A notification for one recipient inside one org (COMM-03/04).

    `dedupe_key` (e.g. `sla_overdue:<request_id>`) makes events like SLA escalation
    exactly-once even when the scanner runs repeatedly or concurrently.
    """

    __tablename__ = "notifications"

    recipient_user_id: Mapped[uuid.UUID] = _user_fk()
    request_id: Mapped[uuid.UUID | None] = optional_uuid_col()
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dedupe_key: Mapped[str | None] = mapped_column(String(120))

    __table_args__ = (
        org_unique(),
        org_fk("request_id", "service_requests"),
        UniqueConstraint("organization_id", "recipient_user_id", "dedupe_key"),
        Index("ix_notifications_recipient", "organization_id", "recipient_user_id", "created_at"),
        Index(
            "ix_notifications_unread",
            "organization_id",
            "recipient_user_id",
            postgresql_where=text("read_at IS NULL"),
        ),
    )


class Feedback(OrgScopedMixin, Base):
    """Customer rating of a completed request (WEB-02). One per request."""

    __tablename__ = "feedback"

    request_id: Mapped[uuid.UUID] = uuid_col()
    customer_membership_id: Mapped[uuid.UUID] = uuid_col()
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, server_default="")

    __table_args__ = (
        org_unique(),
        UniqueConstraint("request_id"),
        org_fk("request_id", "service_requests"),
        org_fk("customer_membership_id", "organization_memberships"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
    )


class IdempotencyKey(OrgScopedMixin, Base):
    """Stored result of a retryable command (API-03): same key + same payload -> same
    response; same key + different payload -> 409."""

    __tablename__ = "idempotency_keys"

    user_id: Mapped[uuid.UUID] = _user_fk()
    scope: Mapped[str] = mapped_column(String(64), nullable=False)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        org_unique(),
        UniqueConstraint("organization_id", "user_id", "scope", "key"),
    )
