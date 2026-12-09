"""Create financial schema with cost tracking tables and views.

Revision ID: 002
Revises: 001
Create Date: 2025-01-01
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "002"
down_revision: str | None = "001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS financial;")

    op.execute("""
        CREATE TABLE financial.cost_entries (
            id                  SERIAL PRIMARY KEY,
            billing_code        TEXT NOT NULL REFERENCES shared.projects(billing_code),
            source              TEXT NOT NULL,
            category            TEXT NOT NULL,
            amount_usd          NUMERIC(12,4) NOT NULL,
            quantity            NUMERIC,
            unit                TEXT,
            timestamp           TIMESTAMPTZ NOT NULL,
            agent_identity_id   TEXT,
            linear_task_id      TEXT,
            model_name          TEXT,
            environment         TEXT,
            cluster             TEXT,
            metadata            JSONB,
            created_at          TIMESTAMPTZ DEFAULT now()
        );
    """)

    op.execute("CREATE INDEX idx_cost_billing_time ON financial.cost_entries (billing_code, timestamp);")
    op.execute("CREATE INDEX idx_cost_source ON financial.cost_entries (source, timestamp);")
    op.execute(
        "CREATE INDEX idx_cost_task ON financial.cost_entries (linear_task_id) WHERE linear_task_id IS NOT NULL;"
    )
    op.execute(
        "CREATE INDEX idx_cost_agent ON financial.cost_entries (agent_identity_id) WHERE agent_identity_id IS NOT NULL;"
    )

    # Materialized view: daily spend per project
    op.execute("""
        CREATE MATERIALIZED VIEW financial.project_spend_daily AS
        SELECT
            billing_code,
            date_trunc('day', timestamp) AS day,
            source,
            category,
            SUM(amount_usd)   AS total_usd,
            COUNT(*)          AS entry_count
        FROM financial.cost_entries
        GROUP BY billing_code, date_trunc('day', timestamp), source, category;
    """)

    # Materialized view: budget status per project
    op.execute("""
        CREATE MATERIALIZED VIEW financial.project_budget_status AS
        SELECT
            b.billing_code,
            b.budget_type,
            b.amount_usd        AS budget_usd,
            COALESCE(s.spent, 0) AS spent_usd,
            b.amount_usd - COALESCE(s.spent, 0) AS remaining_usd,
            CASE
                WHEN b.amount_usd > 0
                THEN ROUND((COALESCE(s.spent, 0) / b.amount_usd) * 100, 2)
                ELSE 0
            END AS pct_used
        FROM shared.budgets b
        LEFT JOIN (
            SELECT billing_code, SUM(amount_usd) AS spent
            FROM financial.cost_entries
            WHERE timestamp >= date_trunc('month', now())
            GROUP BY billing_code
        ) s ON b.billing_code = s.billing_code
        WHERE b.effective_from <= now()
          AND (b.effective_to IS NULL OR b.effective_to >= now());
    """)

    # View: cost per feature (Linear task)
    op.execute("""
        CREATE VIEW financial.cost_per_feature AS
        SELECT
            linear_task_id,
            billing_code,
            SUM(amount_usd) AS total_usd,
            COUNT(*)        AS entry_count,
            MIN(timestamp)  AS first_cost,
            MAX(timestamp)  AS last_cost
        FROM financial.cost_entries
        WHERE linear_task_id IS NOT NULL
        GROUP BY linear_task_id, billing_code;
    """)

    # View: agent efficiency
    op.execute("""
        CREATE VIEW financial.agent_efficiency AS
        SELECT
            agent_identity_id,
            billing_code,
            model_name,
            SUM(amount_usd)     AS total_usd,
            COUNT(*)            AS entry_count,
            AVG(amount_usd)     AS avg_cost_per_entry
        FROM financial.cost_entries
        WHERE agent_identity_id IS NOT NULL
        GROUP BY agent_identity_id, billing_code, model_name;
    """)


def downgrade() -> None:
    op.execute("DROP SCHEMA financial CASCADE;")
