"""Phase 3: resolution note on status history and indexes for request lists.

- request_status_history.note: resolution note of BLOCKED -> IN_PROGRESS (LIFE-04).
- Indexes for request list filters/sorting (REQ-04, API-07), the request timeline,
  asset history and the "current assignment of a request" lookup.

Revision ID: 0003_phase3_requests
Revises: 0002_core_schema
Create Date: 2026-11-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_phase3_requests"
down_revision: str | None = "0002_core_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("request_status_history", sa.Column("note", sa.Text(), nullable=True))
    op.create_index(
        "ix_service_requests_org_priority",
        "service_requests",
        ["organization_id", "priority"],
    )
    op.create_index(
        "ix_service_requests_org_customer_created",
        "service_requests",
        ["organization_id", "customer_membership_id", "created_at"],
    )
    op.create_index(
        "ix_service_requests_org_property",
        "service_requests",
        ["organization_id", "property_id"],
    )
    op.create_index(
        "ix_service_requests_org_category",
        "service_requests",
        ["organization_id", "category_id"],
    )
    op.create_index(
        "ix_request_status_history_request_created",
        "request_status_history",
        ["request_id", "created_at"],
    )
    op.create_index(
        "ix_asset_service_history_asset_occurred",
        "asset_service_history",
        ["asset_id", "occurred_at"],
    )
    op.create_index(
        "ix_assignments_request_active",
        "assignments",
        ["request_id"],
        postgresql_where=sa.text("is_active"),
    )


def downgrade() -> None:
    op.drop_index("ix_assignments_request_active", table_name="assignments")
    op.drop_index("ix_asset_service_history_asset_occurred", table_name="asset_service_history")
    op.drop_index("ix_request_status_history_request_created", table_name="request_status_history")
    op.drop_index("ix_service_requests_org_category", table_name="service_requests")
    op.drop_index("ix_service_requests_org_property", table_name="service_requests")
    op.drop_index("ix_service_requests_org_customer_created", table_name="service_requests")
    op.drop_index("ix_service_requests_org_priority", table_name="service_requests")
    op.drop_column("request_status_history", "note")
