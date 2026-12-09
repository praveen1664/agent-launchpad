"""Seed shared.mcp_registry with default MCP servers.

Revision ID: 004
Revises: 003
Create Date: 2025-01-04
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "004"
down_revision: str = "003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Default MCP servers to seed.
_SERVERS = [
    ("github", "integration", "http://mcp-github:8080", "sse", "oauth"),
    ("linear", "integration", "http://mcp-linear:8080", "sse", "api_key"),
    ("notion", "integration", "http://mcp-notion:8080", "sse", "api_key"),
    ("slack", "integration", "http://mcp-slack:8080", "sse", "oauth"),
    ("launchpad", "platform", "http://mcp-launchpad:8080", "sse", "internal"),
    ("observability", "operations", "http://mcp-observability:8080", "sse", "internal"),
    ("k8s_events_eks", "operations", "http://mcp-k8s-eks:8080", "sse", "service_account"),
    ("k8s_events_rke2", "operations", "http://mcp-k8s-rke2:8080", "sse", "service_account"),
    ("argocd", "operations", "http://mcp-argocd:8080", "sse", "api_key"),
    ("infisical", "operations", "http://mcp-infisical:8080", "sse", "api_key"),
    ("knowledge_graph", "data", "http://mcp-knowledge-graph:8080", "sse", "internal"),
    ("financial_dw", "data", "http://mcp-financial-dw:8080", "sse", "internal"),
]


def upgrade() -> None:
    for name, type_, url, transport, auth_method in _SERVERS:
        op.execute(f"""
            INSERT INTO shared.mcp_registry (name, type, url, transport, auth_method, status)
            VALUES ('{name}', '{type_}', '{url}', '{transport}', '{auth_method}', 'active')
            ON CONFLICT (name) DO NOTHING;
        """)


def downgrade() -> None:
    names = ", ".join(f"'{s[0]}'" for s in _SERVERS)
    op.execute(f"DELETE FROM shared.mcp_registry WHERE name IN ({names});")
