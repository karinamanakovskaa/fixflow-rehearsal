"""Phase 5a: estimate invariants and immutable notes.

- estimates: at most one DRAFT and at most one "current sent" estimate
  (AWAITING_APPROVAL / APPROVED / REJECTED) per request (partial unique indexes), so two
  concurrent "create version" / "submit" commands cannot both succeed.
- estimates: a trigger keeps a submitted estimate immutable (EST-02): once it left DRAFT
  only its status/decision columns may change, the status only moves forward, and it can
  never be deleted.
- estimate_lines: lines can be added, changed or removed only while the estimate is DRAFT.
- work_notes: append-only (COMM-02), like audit_events.

Revision ID: 0005_phase5a_estimates_notes
Revises: 0004_phase4_scheduling
Create Date: 2026-11-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_phase5a_estimates_notes"
down_revision: str | None = "0004_phase4_scheduling"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ESTIMATE_GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION estimates_guard_sent() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status <> 'DRAFT' THEN
            RAISE EXCEPTION 'estimate % is %, it cannot be deleted', OLD.id, OLD.status
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN OLD;
    END IF;
    IF OLD.status <> 'DRAFT' AND (
        NEW.organization_id, NEW.request_id, NEW.version, NEW.supersedes_id,
        NEW.labor_minutes, NEW.labor_rate_tyiyn_per_hour, NEW.labor_total_tyiyn,
        NEW.materials_total_tyiyn, NEW.total_tyiyn, NEW.created_by_user_id,
        NEW.submitted_at
    ) IS DISTINCT FROM (
        OLD.organization_id, OLD.request_id, OLD.version, OLD.supersedes_id,
        OLD.labor_minutes, OLD.labor_rate_tyiyn_per_hour, OLD.labor_total_tyiyn,
        OLD.materials_total_tyiyn, OLD.total_tyiyn, OLD.created_by_user_id,
        OLD.submitted_at
    ) THEN
        RAISE EXCEPTION 'estimate % is %, its content is immutable', OLD.id, OLD.status
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
        (OLD.status = 'DRAFT' AND NEW.status IN ('AWAITING_APPROVAL', 'SUPERSEDED'))
        OR (OLD.status = 'AWAITING_APPROVAL'
            AND NEW.status IN ('APPROVED', 'REJECTED', 'SUPERSEDED'))
        OR (OLD.status IN ('APPROVED', 'REJECTED') AND NEW.status = 'SUPERSEDED')
    ) THEN
        RAISE EXCEPTION 'estimate % cannot move from % to %', OLD.id, OLD.status, NEW.status
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

ESTIMATE_LINES_GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION estimate_lines_guard_draft() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    parent_status text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        SELECT status INTO parent_status FROM estimates WHERE id = OLD.estimate_id;
    ELSE
        SELECT status INTO parent_status FROM estimates WHERE id = NEW.estimate_id;
        IF TG_OP = 'UPDATE' AND NEW.estimate_id <> OLD.estimate_id THEN
            RAISE EXCEPTION 'an estimate line cannot move to another estimate'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    IF parent_status IS DISTINCT FROM 'DRAFT' THEN
        RAISE EXCEPTION 'lines of a % estimate are immutable', parent_status
            USING ERRCODE = 'check_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$
"""

NOTES_IMMUTABLE_FUNCTION = """
CREATE OR REPLACE FUNCTION work_notes_reject_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'work_notes are immutable (% rejected)', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$
"""

SENT_STATUSES = "status IN ('AWAITING_APPROVAL', 'APPROVED', 'REJECTED')"


def upgrade() -> None:
    op.create_index(
        "uq_estimates_one_draft_per_request",
        "estimates",
        ["request_id"],
        unique=True,
        postgresql_where=sa.text("status = 'DRAFT'"),
    )
    op.create_index(
        "uq_estimates_one_current_per_request",
        "estimates",
        ["request_id"],
        unique=True,
        postgresql_where=sa.text(SENT_STATUSES),
    )
    op.execute(ESTIMATE_GUARD_FUNCTION)
    op.execute(
        "CREATE TRIGGER estimates_guard_sent BEFORE UPDATE OR DELETE ON estimates "
        "FOR EACH ROW EXECUTE FUNCTION estimates_guard_sent()"
    )
    op.execute(ESTIMATE_LINES_GUARD_FUNCTION)
    op.execute(
        "CREATE TRIGGER estimate_lines_guard_draft BEFORE INSERT OR UPDATE OR DELETE "
        "ON estimate_lines FOR EACH ROW EXECUTE FUNCTION estimate_lines_guard_draft()"
    )
    op.execute(NOTES_IMMUTABLE_FUNCTION)
    op.execute(
        "CREATE TRIGGER work_notes_immutable BEFORE UPDATE OR DELETE ON work_notes "
        "FOR EACH ROW EXECUTE FUNCTION work_notes_reject_change()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS work_notes_immutable ON work_notes")
    op.execute("DROP FUNCTION IF EXISTS work_notes_reject_change()")
    op.execute("DROP TRIGGER IF EXISTS estimate_lines_guard_draft ON estimate_lines")
    op.execute("DROP FUNCTION IF EXISTS estimate_lines_guard_draft()")
    op.execute("DROP TRIGGER IF EXISTS estimates_guard_sent ON estimates")
    op.execute("DROP FUNCTION IF EXISTS estimates_guard_sent()")
    op.drop_index("uq_estimates_one_current_per_request", "estimates")
    op.drop_index("uq_estimates_one_draft_per_request", "estimates")
