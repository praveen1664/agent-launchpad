"""Set up Apache AGE extension and knowledge graph.

Revision ID: 003
Revises: 002
Create Date: 2025-01-01
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "003"
down_revision: str | None = "002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS knowledge_graph;")
    op.execute("CREATE EXTENSION IF NOT EXISTS age;")
    op.execute("LOAD 'age';")
    op.execute('SET search_path = ag_catalog, "$user", public;')
    op.execute("SELECT create_graph('launchpad');")


def downgrade() -> None:
    op.execute("LOAD 'age';")
    op.execute('SET search_path = ag_catalog, "$user", public;')
    op.execute("SELECT drop_graph('launchpad', true);")
    op.execute("DROP SCHEMA knowledge_graph CASCADE;")
