"""Add chain tracing columns and indexes to audit_log.

Revision ID: 005
Revises: 004
Create Date: 2026-02-15
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "005"
down_revision: str = "004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE shared.audit_log ADD COLUMN correlation_id TEXT;")
    op.execute("ALTER TABLE shared.audit_log ADD COLUMN parent_action_id INTEGER;")
    op.execute("ALTER TABLE shared.audit_log ADD COLUMN trace_id TEXT;")
    op.execute("ALTER TABLE shared.audit_log ADD COLUMN outcome TEXT DEFAULT 'success';")

    op.execute(
        "CREATE INDEX idx_audit_trace ON shared.audit_log (trace_id, timestamp) "
        "WHERE trace_id IS NOT NULL;"
    )
    op.execute(
        "CREATE INDEX idx_audit_correlation ON shared.audit_log (correlation_id) "
        "WHERE correlation_id IS NOT NULL;"
    )
    op.execute(
        "CREATE INDEX idx_audit_parent ON shared.audit_log (parent_action_id) "
        "WHERE parent_action_id IS NOT NULL;"
    )
    op.execute(
        "CREATE INDEX idx_audit_details ON shared.audit_log USING GIN (details jsonb_path_ops) "
        "WHERE details IS NOT NULL;"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS shared.idx_audit_details;")
    op.execute("DROP INDEX IF EXISTS shared.idx_audit_parent;")
    op.execute("DROP INDEX IF EXISTS shared.idx_audit_correlation;")
    op.execute("DROP INDEX IF EXISTS shared.idx_audit_trace;")

    op.execute("ALTER TABLE shared.audit_log DROP COLUMN outcome;")
    op.execute("ALTER TABLE shared.audit_log DROP COLUMN trace_id;")
    op.execute("ALTER TABLE shared.audit_log DROP COLUMN parent_action_id;")
    op.execute("ALTER TABLE shared.audit_log DROP COLUMN correlation_id;")
