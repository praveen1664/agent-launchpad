"""Pydantic models for RBAC domain objects."""

from pydantic import BaseModel


class RolePermission(BaseModel):
    """A single server permission entry."""

    server_name: str
    allowed_tools: list[str]


class AgentRole(BaseModel):
    """An agent's role with its access grants."""

    role_id: str
    role_type: str
    billing_code: str
    mcp_access: dict[str, list[str]]
    model_access: list[str]


class McpAccess(BaseModel):
    """Mapping of MCP server names to permitted tools."""

    servers: dict[str, list[str]]
