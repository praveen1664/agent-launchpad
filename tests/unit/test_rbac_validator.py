"""Tests for launchpad.rbac.validator — MCP server validation against the registry."""

from launchpad.rbac.models import AgentRole
from launchpad.rbac.validator import is_role_valid, validate_role_mcp_servers


def _make_role(mcp_servers: dict[str, list[str]]) -> AgentRole:
    """Helper to build an AgentRole with the given mcp_access."""
    return AgentRole(
        role_id="role_test_proj_agent_coder",
        role_type="coder",
        billing_code="test_proj",
        mcp_access=mcp_servers,
        model_access=["claude-sonnet-4-5-20250929"],
    )


class TestValidateRoleMcpServers:
    def test_valid_role_all_servers_known(self):
        """All servers in mcp_access are in the registry -- returns empty list."""
        role = _make_role({"github": ["*"], "linear": ["*"], "slack": ["*"]})
        violations = validate_role_mcp_servers(role)
        assert violations == []

    def test_invalid_role_unknown_server(self):
        """Unknown server in mcp_access -- returns the unknown server name."""
        role = _make_role({"github": ["*"], "totally_fake_server": ["*"]})
        violations = validate_role_mcp_servers(role)
        assert violations == ["totally_fake_server"]

    def test_empty_mcp_access_is_valid(self):
        """Empty mcp_access dict is trivially valid."""
        role = _make_role({})
        violations = validate_role_mcp_servers(role)
        assert violations == []

    def test_mixed_known_and_unknown_servers(self):
        """Mix of known and unknown -- returns only the unknown ones."""
        role = _make_role({
            "github": ["*"],
            "unknown_a": ["*"],
            "slack": ["*"],
            "unknown_b": ["create_pr"],
        })
        violations = validate_role_mcp_servers(role)
        assert set(violations) == {"unknown_a", "unknown_b"}


class TestIsRoleValid:
    def test_valid_role_returns_true(self):
        role = _make_role({"github": ["*"], "launchpad": ["*"]})
        assert is_role_valid(role) is True

    def test_invalid_role_returns_false(self):
        role = _make_role({"github": ["*"], "nonexistent": ["*"]})
        assert is_role_valid(role) is False

    def test_empty_mcp_access_returns_true(self):
        role = _make_role({})
        assert is_role_valid(role) is True
