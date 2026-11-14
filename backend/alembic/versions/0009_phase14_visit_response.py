"""Phase 14: the customer's answer to a planned visit (original feature).

- assignments.customer_response (CONFIRMED | CANNOT_ATTEND), when it was given, an optional
  comment and, for CANNOT_ATTEND, the new window the customer asks for.
- The answer belongs to one assignment row: a reschedule inserts a new row, so the new time
  starts without an answer.
- One CHECK keeps the shape consistent (no answer = all empty; CONFIRMED = no window;
  CANNOT_ATTEND = a window with end > start).

Revision ID: 0009_phase14_visit_response
Revises: 0008_phase6b_pm_reports
Create Date: 2026-11-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# A frozen copy of app.models.domain.CUSTOMER_RESPONSE_SHAPE (migrations are history).
CUSTOMER_RESPONSE_SHAPE = (
    "(customer_response IS NULL AND customer_response_at IS NULL"
    " AND customer_window_start_at IS NULL AND customer_window_end_at IS NULL)"
    " OR (customer_response = 'CONFIRMED' AND customer_response_at IS NOT NULL"
    " AND customer_window_start_at IS NULL AND customer_window_end_at IS NULL)"
    " OR (customer_response = 'CANNOT_ATTEND' AND customer_response_at IS NOT NULL"
    " AND customer_window_start_at IS NOT NULL"
    " AND customer_window_end_at > customer_window_start_at)"
)

revision: str = "0009_phase14_visit_response"
down_revision: str | None = "0008_phase6b_pm_reports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("assignments", sa.Column("customer_response", sa.String(16), nullable=True))
    op.add_column(
        "assignments",
        sa.Column("customer_response_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("assignments", sa.Column("customer_response_comment", sa.Text(), nullable=True))
    op.add_column(
        "assignments",
        sa.Column("customer_window_start_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "assignments",
        sa.Column("customer_window_end_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_assignments_customer_response_valid"),
        "assignments",
        "customer_response IN ('CONFIRMED', 'CANNOT_ATTEND')",
    )
    op.create_check_constraint(
        op.f("ck_assignments_customer_response_shape"),
        "assignments",
        CUSTOMER_RESPONSE_SHAPE,
    )
    # The dispatcher filter "asks to reschedule" looks only at active visits.
    op.create_index(
        "ix_assignments_org_response_active",
        "assignments",
        ["organization_id", "customer_response"],
        postgresql_where=sa.text("is_active"),
    )


def downgrade() -> None:
    op.drop_index("ix_assignments_org_response_active", "assignments")
    op.drop_constraint(op.f("ck_assignments_customer_response_shape"), "assignments", type_="check")
    op.drop_constraint(op.f("ck_assignments_customer_response_valid"), "assignments", type_="check")
    for column in (
        "customer_window_end_at",
        "customer_window_start_at",
        "customer_response_comment",
        "customer_response_at",
        "customer_response",
    ):
        op.drop_column("assignments", column)
