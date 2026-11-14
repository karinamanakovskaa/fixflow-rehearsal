"""Phase 5b: uploaded files and notifications.

- evidence_files.kind: REQUEST (customer photo, at most 3 per request), EVIDENCE
  (technician photo of the work, LIFE-05) or NOTE (attachment of a work note).
- evidence_files: a file row never changes, except that `note_id` may be set once (from
  NULL) when a note claims its attachment; rows are never deleted. The bytes on disk
  belong to the row, so the row is the only way to reach them.
- notifications: partial index for the unread counter.

Revision ID: 0006_phase5b_files_notifications
Revises: 0005_phase5a_estimates_notes
Create Date: 2026-11-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_phase5b_files_notifications"
down_revision: str | None = "0005_phase5a_estimates_notes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FILES_GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION evidence_files_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'evidence_files rows cannot be deleted'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF (
        NEW.id, NEW.organization_id, NEW.request_id, NEW.kind, NEW.uploaded_by_user_id,
        NEW.storage_name, NEW.original_name, NEW.content_type, NEW.size_bytes,
        NEW.width, NEW.height, NEW.client_command_id, NEW.payload_hash, NEW.created_at
    ) IS DISTINCT FROM (
        OLD.id, OLD.organization_id, OLD.request_id, OLD.kind, OLD.uploaded_by_user_id,
        OLD.storage_name, OLD.original_name, OLD.content_type, OLD.size_bytes,
        OLD.width, OLD.height, OLD.client_command_id, OLD.payload_hash, OLD.created_at
    ) OR (OLD.note_id IS NOT NULL AND NEW.note_id IS DISTINCT FROM OLD.note_id) THEN
        RAISE EXCEPTION 'evidence_files row % is immutable', OLD.id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$
"""


def upgrade() -> None:
    op.add_column(
        "evidence_files",
        sa.Column("kind", sa.String(length=16), nullable=False, server_default="EVIDENCE"),
    )
    op.alter_column("evidence_files", "kind", server_default=None)
    op.create_check_constraint(
        op.f("ck_evidence_files_kind_valid"),
        "evidence_files",
        "kind IN ('REQUEST', 'EVIDENCE', 'NOTE')",
    )
    op.create_index(
        "ix_evidence_files_request_kind",
        "evidence_files",
        ["organization_id", "request_id", "kind"],
    )
    op.execute(FILES_GUARD_FUNCTION)
    op.execute(
        "CREATE TRIGGER evidence_files_guard BEFORE UPDATE OR DELETE ON evidence_files "
        "FOR EACH ROW EXECUTE FUNCTION evidence_files_guard()"
    )
    op.create_index(
        "ix_notifications_unread",
        "notifications",
        ["organization_id", "recipient_user_id"],
        postgresql_where=sa.text("read_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_notifications_unread", "notifications")
    op.execute("DROP TRIGGER IF EXISTS evidence_files_guard ON evidence_files")
    op.execute("DROP FUNCTION IF EXISTS evidence_files_guard()")
    op.drop_index("ix_evidence_files_request_kind", "evidence_files")
    op.drop_constraint(op.f("ck_evidence_files_kind_valid"), "evidence_files", type_="check")
    op.drop_column("evidence_files", "kind")
