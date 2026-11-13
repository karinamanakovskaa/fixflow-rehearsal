"""Phase 4: indexes for availability checks, candidates and schedules.

- assignments (technician_id, start_at): a technician's visits in a time range
  (overlap pre-check, load, day/week schedule). The no-overlap EXCLUDE constraint itself
  exists since 0002.
- technician_time_off (technician_id, start_at): time off of a technician in a range.
- technician_availability (technician_id, weekday): weekly intervals of one weekday.

Revision ID: 0004_phase4_scheduling
Revises: 0003_phase3_requests
Create Date: 2026-11-13
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004_phase4_scheduling"
down_revision: str | None = "0003_phase3_requests"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_assignments_technician_start", "assignments", ["technician_id", "start_at"])
    op.create_index(
        "ix_technician_time_off_technician_start",
        "technician_time_off",
        ["technician_id", "start_at"],
    )
    op.create_index(
        "ix_technician_availability_technician_weekday",
        "technician_availability",
        ["technician_id", "weekday"],
    )


def downgrade() -> None:
    op.drop_index("ix_technician_availability_technician_weekday", "technician_availability")
    op.drop_index("ix_technician_time_off_technician_start", "technician_time_off")
    op.drop_index("ix_assignments_technician_start", "assignments")
