"""Validation rules for ProjectManifest beyond schema-level checks."""

import re

from launchpad.mcp_servers.registry import get_known_servers
from launchpad.spec.schema import ProjectManifest

_BILLING_CODE_RE = re.compile(r"^[a-z][a-z0-9]*(_[a-z][a-z0-9]*)*$")


def validate_manifest(manifest: ProjectManifest) -> list[str]:
    """Return a list of error strings. Empty list means the manifest is valid."""
    errors: list[str] = []

    # Check billing_code format (lowercase, underscore-separated)
    if not _BILLING_CODE_RE.match(manifest.project.billing_code):
        errors.append(
            f"billing_code '{manifest.project.billing_code}' must be lowercase "
            "and underscore-separated (e.g. 'fintech_payment_gateway')"
        )

    # Check agent budget sum <= monthly.ai_tokens_usd
    agent_budget_sum = sum(role.budget_monthly_usd for role in manifest.agents.roles)
    if agent_budget_sum > manifest.budget.monthly.ai_tokens_usd:
        errors.append(
            f"Agent budget sum ({agent_budget_sum}) exceeds monthly ai_tokens_usd "
            f"({manifest.budget.monthly.ai_tokens_usd})"
        )

    # Check all MCP servers are from the known list
    known = get_known_servers()
    for role in manifest.agents.roles:
        for server in role.mcp_servers:
            if server not in known:
                errors.append(
                    f"Unknown MCP server '{server}' in agent role '{role.name}'. "
                    f"Known servers: {sorted(known)}"
                )

    return errors
