"""Phase 6b: preventive maintenance plans and reports (PM-01..05, REPORT-01..06).

- maintenance_plans: title/description get the same length limits as service_requests,
  so a request generated from a plan can never violate its own CHECK constraints.
  (UNIQUE(maintenance_plan_id, occurrence_date) on service_requests exists since 0002.)
- Indexes for period reports: completions, estimate decisions, material usage by time.

Revision ID: 0008_phase6b_pm_reports
Revises: 0007_phase6a_sla
Create Date: 2026-11-13
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008_phase6b_pm_reports"
down_revision: str | None = "0007_phase6a_sla"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_check_constraint(
        op.f("ck_maintenance_plans_title_length"),
        "maintenance_plans",
        "char_length(title) BETWEEN 5 AND 120",
    )
    op.create_check_constraint(
        op.f("ck_maintenance_plans_description_length"),
        "maintenance_plans",
        "char_length(description) BETWEEN 20 AND 3000",
    )
    op.create_index(
        "ix_service_requests_org_completed",
        "service_requests",
        ["organization_id", "completed_at"],
    )
    op.create_index("ix_estimates_org_decided", "estimates", ["organization_id", "decided_at"])
    op.create_index(
        "ix_material_usages_org_created", "material_usages", ["organization_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_material_usages_org_created", "material_usages")
    op.drop_index("ix_estimates_org_decided", "estimates")
    op.drop_index("ix_service_requests_org_completed", "service_requests")
    op.drop_constraint(
        op.f("ck_maintenance_plans_description_length"), "maintenance_plans", type_="check"
    )
    op.drop_constraint(
        op.f("ck_maintenance_plans_title_length"), "maintenance_plans", type_="check"
    )
