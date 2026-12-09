"""Validates agent roles against the MCP server registry."""

from launchpad.mcp_servers.registry import get_known_servers
from launchpad.rbac.models import AgentRole


def validate_role_mcp_servers(role: AgentRole) -> list[str]:
    """Check that every MCP server in the role's access is in the registry.

    Returns a list of server names that are NOT in the known server set
    (i.e., violations). An empty list means the role is valid.
    """
    known = get_known_servers()
    return [server for server in role.mcp_access if server not in known]


def is_role_valid(role: AgentRole) -> bool:
    """Return True if the role's MCP access only references known servers."""
    return len(validate_role_mcp_servers(role)) == 0
