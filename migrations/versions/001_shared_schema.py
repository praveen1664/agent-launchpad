"""Create shared schema tables.

Revision ID: 001
Revises: None
Create Date: 2025-01-01
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS shared;")

    op.execute("""
        CREATE TABLE shared.projects (
            billing_code    TEXT PRIMARY KEY,
            business_unit   TEXT NOT NULL,
            project_name    TEXT NOT NULL,
            status          TEXT DEFAULT 'active',
            sponsor_email   TEXT NOT NULL,
            created_at      TIMESTAMPTZ DEFAULT now(),
            project_yaml    JSONB,
            metadata        JSONB
        );
    """)

    op.execute("""
        CREATE TABLE shared.budgets (
            id              SERIAL PRIMARY KEY,
            billing_code    TEXT NOT NULL REFERENCES shared.projects(billing_code),
            budget_type     TEXT NOT NULL,
            period          TEXT NOT NULL,
            amount_usd      NUMERIC(12,2) NOT NULL,
            effective_from  TIMESTAMP NOT NULL,
            effective_to    TIMESTAMP,
            approved_by     TEXT NOT NULL,
            created_at      TIMESTAMPTZ DEFAULT now()
        );
    """)

    op.execute("""
        CREATE TABLE shared.agent_identities (
            id                  TEXT PRIMARY KEY,
            billing_code        TEXT NOT NULL REFERENCES shared.projects(billing_code),
            agent_type          TEXT NOT NULL,
            sponsor_email       TEXT NOT NULL,
            model_default       TEXT NOT NULL,
            litellm_team_id     TEXT,
            litellm_key_id      TEXT,
            budget_monthly_usd  NUMERIC(10,2) NOT NULL,
            mcp_servers         TEXT[] NOT NULL,
            status              TEXT DEFAULT 'active',
            ttl_days            INTEGER DEFAULT 90,
            created_at          TIMESTAMPTZ DEFAULT now(),
            expires_at          TIMESTAMPTZ,
            metadata            JSONB
        );
    """)

    op.execute("""
        CREATE TABLE shared.rbac_roles (
            role_id         TEXT PRIMARY KEY,
            role_type       TEXT NOT NULL,
            billing_code    TEXT NOT NULL REFERENCES shared.projects(billing_code),
            mcp_access      JSONB NOT NULL,
            model_access    TEXT[],
            created_at      TIMESTAMPTZ DEFAULT now()
        );
    """)

    op.execute("""
        CREATE TABLE shared.mcp_registry (
            name            TEXT PRIMARY KEY,
            type            TEXT NOT NULL,
            url             TEXT NOT NULL,
            transport       TEXT DEFAULT 'sse',
            auth_method     TEXT NOT NULL,
            status          TEXT DEFAULT 'active',
            capabilities    JSONB,
            created_at      TIMESTAMPTZ DEFAULT now()
        );
    """)

    op.execute("""
        CREATE TABLE shared.audit_log (
            id              SERIAL PRIMARY KEY,
            timestamp       TIMESTAMPTZ DEFAULT now(),
            actor_id        TEXT NOT NULL,
            actor_type      TEXT NOT NULL,
            billing_code    TEXT,
            action          TEXT NOT NULL,
            target_system   TEXT,
            target_resource TEXT,
            details         JSONB,
            cost_usd        NUMERIC(10,4)
        );
    """)

    op.execute("CREATE INDEX idx_audit_billing ON shared.audit_log (billing_code, timestamp);")
    op.execute("CREATE INDEX idx_audit_actor ON shared.audit_log (actor_id, timestamp);")


def downgrade() -> None:
    op.execute("DROP SCHEMA shared CASCADE;")
