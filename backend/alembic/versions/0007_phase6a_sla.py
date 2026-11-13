"""Phase 6a: SLA clock, events and escalations (SLA-01..07).

- sla_events: append-only history of the SLA clock of each request (trigger below);
- sla_escalations: UNIQUE(organization_id, request_id) -> one escalation per request ever;
- service_requests.sla_*: cache of the computed deadline / AT_RISK moment / frozen result,
  written by `services/sla.py`, used by list filters and sorting.

Existing requests get a STARTED event at their creation time (with the current priority,
the original one is unknown), a PAUSED event for an estimate waiting for approval and a
STOPPED event for completed, closed and canceled requests. The cache columns are filled by
the first `python -m app.cli sla-scan` (it refreshes every open request).

Revision ID: 0007_phase6a_sla
Revises: 0006_phase5b_files_notifications
Create Date: 2026-11-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_phase6a_sla"
down_revision: str | None = "0006_phase5b_files_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "'STARTED', 'PAUSED', 'RESUMED', 'PRIORITY_CHANGED', 'STOPPED', 'REOPENED'"
PRIORITIES = "'LOW', 'NORMAL', 'HIGH'"
STATUSES = "'ON_TRACK', 'AT_RISK', 'OVERDUE'"

SLA_EVENTS_GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION sla_events_reject_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'sla_events rows are append-only'
        USING ERRCODE = 'insufficient_privilege';
END;
$$
"""


def _base_columns() -> list[sa.Column]:
    return [
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def _org_constraints(table: str) -> list[sa.Constraint]:
    return [
        sa.ForeignKeyConstraint(
            ["organization_id", "request_id"],
            ["service_requests.organization_id", "service_requests.id"],
            name=op.f(f"fk_{table}_organization_id_request_id_service_requests"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f(f"fk_{table}_organization_id_organizations"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("organization_id", "id", name=op.f(f"uq_{table}_organization_id_id")),
    ]


def upgrade() -> None:
    # --- cache columns on service_requests ---------------------------------------------
    for name in ("sla_due_at", "sla_at_risk_at", "sla_paused_at", "sla_stopped_at"):
        op.add_column("service_requests", sa.Column(name, sa.DateTime(timezone=True)))
    op.add_column("service_requests", sa.Column("sla_final_status", sa.String(length=10)))
    op.add_column("service_requests", sa.Column("sla_final_remaining_seconds", sa.BigInteger()))
    op.create_check_constraint(
        op.f("ck_service_requests_sla_final_status_valid"),
        "service_requests",
        f"sla_final_status IN ({STATUSES})",
    )
    op.create_index(
        "ix_service_requests_org_sla_due", "service_requests", ["organization_id", "sla_due_at"]
    )

    # --- sla_events --------------------------------------------------------------------
    op.create_table(
        "sla_events",
        sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("priority", sa.String(length=8), nullable=True),
        sa.Column("actor_user_id", sa.UUID(), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        *_base_columns(),
        *_org_constraints("sla_events"),
        sa.ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], name=op.f("fk_sla_events_actor_user_id_users")
        ),
        sa.CheckConstraint(f"kind IN ({KINDS})", name=op.f("ck_sla_events_kind_valid")),
        sa.CheckConstraint(
            f"priority IN ({PRIORITIES})", name=op.f("ck_sla_events_priority_valid")
        ),
        sa.CheckConstraint(
            "(kind IN ('STARTED', 'PRIORITY_CHANGED')) = (priority IS NOT NULL)",
            name=op.f("ck_sla_events_priority_with_kind"),
        ),
    )
    op.create_index(op.f("ix_sla_events_organization_id"), "sla_events", ["organization_id"])
    op.create_index(
        "ix_sla_events_request_order", "sla_events", ["request_id", "occurred_at", "seq"]
    )
    op.execute(SLA_EVENTS_GUARD_FUNCTION)
    op.execute(
        "CREATE TRIGGER sla_events_append_only BEFORE UPDATE OR DELETE ON sla_events "
        "FOR EACH ROW EXECUTE FUNCTION sla_events_reject_change()"
    )

    # --- sla_escalations ---------------------------------------------------------------
    op.create_table(
        "sla_escalations",
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("priority", sa.String(length=8), nullable=False),
        *_base_columns(),
        *_org_constraints("sla_escalations"),
        sa.UniqueConstraint(
            "organization_id",
            "request_id",
            name=op.f("uq_sla_escalations_organization_id_request_id"),
        ),
        sa.CheckConstraint(
            f"priority IN ({PRIORITIES})", name=op.f("ck_sla_escalations_priority_valid")
        ),
    )
    op.create_index(
        op.f("ix_sla_escalations_organization_id"), "sla_escalations", ["organization_id"]
    )

    # --- backfill events of existing requests --------------------------------------------
    op.execute(
        "INSERT INTO sla_events (organization_id, request_id, kind, occurred_at, priority) "
        "SELECT organization_id, id, 'STARTED', created_at, priority FROM service_requests"
    )
    op.execute(
        "INSERT INTO sla_events (organization_id, request_id, kind, occurred_at) "
        "SELECT e.organization_id, e.request_id, 'PAUSED', GREATEST(e.submitted_at, r.created_at) "
        "FROM estimates e JOIN service_requests r ON r.id = e.request_id "
        "WHERE e.status = 'AWAITING_APPROVAL' AND e.submitted_at IS NOT NULL"
    )
    op.execute(
        "INSERT INTO sla_events (organization_id, request_id, kind, occurred_at) "
        "SELECT r.organization_id, r.id, 'STOPPED', GREATEST(r.created_at, COALESCE("
        "  r.completed_at,"
        "  (SELECT max(h.created_at) FROM request_status_history h"
        "   WHERE h.request_id = r.id AND h.to_status = 'CANCELED'),"
        "  r.updated_at)) "
        "FROM service_requests r WHERE r.status IN ('COMPLETED', 'CLOSED', 'CANCELED')"
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_sla_escalations_organization_id"), "sla_escalations")
    op.drop_table("sla_escalations")
    op.execute("DROP TRIGGER IF EXISTS sla_events_append_only ON sla_events")
    op.execute("DROP FUNCTION IF EXISTS sla_events_reject_change()")
    op.drop_index("ix_sla_events_request_order", "sla_events")
    op.drop_index(op.f("ix_sla_events_organization_id"), "sla_events")
    op.drop_table("sla_events")
    op.drop_index("ix_service_requests_org_sla_due", "service_requests")
    op.drop_constraint(
        op.f("ck_service_requests_sla_final_status_valid"), "service_requests", type_="check"
    )
    for name in (
        "sla_final_remaining_seconds",
        "sla_final_status",
        "sla_stopped_at",
        "sla_paused_at",
        "sla_at_risk_at",
        "sla_due_at",
    ):
        op.drop_column("service_requests", name)
