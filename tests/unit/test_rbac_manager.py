"""Tests for launchpad.rbac — models, manager, and access validation."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from launchpad.rbac.manager import RbacManager
from launchpad.rbac.models import AgentRole


def _make_mock_session_factory():
    """Create a mock async_sessionmaker that returns an async-context-managed session."""
    mock_session = AsyncMock()
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=None)
    mock_session_factory = MagicMock(return_value=mock_session)
    return mock_session_factory, mock_session


class TestProvisionAgent:
    def setup_method(self):
        self.mock_session_factory, self.mock_session = _make_mock_session_factory()
        self.manager = RbacManager(session_factory=self.mock_session_factory)

    async def test_provision_creates_agent_role(self):
        role = await self.manager.provision_agent(
            billing_code="infra_launchpad",
            agent_type="orchestrator",
            model="claude-sonnet-4-5-20250929",
            budget=500.0,
            mcp_servers=["launchpad", "linear", "slack"],
            sponsor="alice@example.com",
        )
        assert isinstance(role, AgentRole)

    async def test_provision_sets_correct_role_id(self):
        role = await self.manager.provision_agent(
            billing_code="infra_launchpad",
            agent_type="orchestrator",
            model="claude-sonnet-4-5-20250929",
            budget=500.0,
            mcp_servers=["launchpad", "linear", "slack"],
            sponsor="alice@example.com",
        )
        assert role.role_id == "role_infra_launchpad_agent_orchestrator"

    async def test_provision_sets_billing_code(self):
        role = await self.manager.provision_agent(
            billing_code="data_pipeline",
            agent_type="coder",
            model="claude-sonnet-4-5-20250929",
            budget=200.0,
            mcp_servers=["github", "linear"],
            sponsor="bob@example.com",
        )
        assert role.billing_code == "data_pipeline"

    async def test_provision_sets_role_type(self):
        role = await self.manager.provision_agent(
            billing_code="infra_launchpad",
            agent_type="sre",
            model="claude-sonnet-4-5-20250929",
            budget=300.0,
            mcp_servers=["observability", "k8s_events_eks"],
            sponsor="carol@example.com",
        )
        assert role.role_type == "sre"

    async def test_provision_sets_mcp_access(self):
        role = await self.manager.provision_agent(
            billing_code="infra_launchpad",
            agent_type="orchestrator",
            model="claude-sonnet-4-5-20250929",
            budget=500.0,
            mcp_servers=["launchpad", "linear", "slack"],
            sponsor="alice@example.com",
        )
        assert "launchpad" in role.mcp_access
        assert "linear" in role.mcp_access
        assert "slack" in role.mcp_access

    async def test_provision_sets_model_access(self):
        role = await self.manager.provision_agent(
            billing_code="infra_launchpad",
            agent_type="orchestrator",
            model="claude-sonnet-4-5-20250929",
            budget=500.0,
            mcp_servers=["launchpad"],
            sponsor="alice@example.com",
        )
        assert "claude-sonnet-4-5-20250929" in role.model_access

    async def test_provision_rejects_invalid_agent_type(self):
        with pytest.raises(ValueError, match="agent_type"):
            await self.manager.provision_agent(
                billing_code="infra_launchpad",
                agent_type="hacker",
                model="claude-sonnet-4-5-20250929",
                budget=500.0,
                mcp_servers=["launchpad"],
                sponsor="alice@example.com",
            )

    async def test_provision_rejects_invalid_billing_code(self):
        with pytest.raises(ValueError, match="billing_code"):
            await self.manager.provision_agent(
                billing_code="INVALID",
                agent_type="orchestrator",
                model="claude-sonnet-4-5-20250929",
                budget=500.0,
                mcp_servers=["launchpad"],
                sponsor="alice@example.com",
            )

    async def test_provision_calls_persist(self):
        """Verify that provision_agent persists the role via session.merge."""
        await self.manager.provision_agent(
            billing_code="infra_launchpad",
            agent_type="orchestrator",
            model="claude-sonnet-4-5-20250929",
            budget=500.0,
            mcp_servers=["launchpad"],
            sponsor="alice@example.com",
        )
        self.mock_session.merge.assert_awaited_once()
        self.mock_session.commit.assert_awaited_once()


class TestValidateAccess:
    def setup_method(self):
        self.mock_session_factory, self.mock_session = _make_mock_session_factory()
        self.manager = RbacManager(session_factory=self.mock_session_factory)

    async def _provision_role(self):
        return await self.manager.provision_agent(
            billing_code="infra_launchpad",
            agent_type="orchestrator",
            model="claude-sonnet-4-5-20250929",
            budget=500.0,
            mcp_servers=["launchpad", "linear", "slack"],
            sponsor="alice@example.com",
        )

    async def test_allows_permitted_server(self):
        role = await self._provision_role()
        assert self.manager.validate_access(role.role_id, "launchpad") is True

    async def test_allows_another_permitted_server(self):
        role = await self._provision_role()
        assert self.manager.validate_access(role.role_id, "linear") is True

    async def test_denies_unpermitted_server(self):
        role = await self._provision_role()
        assert self.manager.validate_access(role.role_id, "github") is False

    async def test_denies_unknown_server(self):
        role = await self._provision_role()
        assert self.manager.validate_access(role.role_id, "nonexistent") is False

    async def test_allows_permitted_tool(self):
        role = await self._provision_role()
        result = self.manager.validate_access(role.role_id, "launchpad", tool_name="list_projects")
        assert result is True

    async def test_denies_tool_on_unpermitted_server(self):
        role = await self._provision_role()
        result = self.manager.validate_access(role.role_id, "github", tool_name="create_pr")
        assert result is False

    async def test_denies_unknown_role_id(self):
        assert self.manager.validate_access("role_unknown_agent_coder", "launchpad") is False


class TestGetMcpAccess:
    def setup_method(self):
        self.mock_session_factory, self.mock_session = _make_mock_session_factory()
        self.manager = RbacManager(session_factory=self.mock_session_factory)

    async def _provision_role(self):
        return await self.manager.provision_agent(
            billing_code="infra_launchpad",
            agent_type="coder",
            model="claude-sonnet-4-5-20250929",
            budget=200.0,
            mcp_servers=["github", "linear", "launchpad"],
            sponsor="bob@example.com",
        )

    async def test_returns_server_tool_map(self):
        role = await self._provision_role()
        access = self.manager.get_mcp_access(role.role_id)
        assert isinstance(access, dict)
        assert "github" in access
        assert "linear" in access
        assert "launchpad" in access

    async def test_returns_list_of_tools_per_server(self):
        role = await self._provision_role()
        access = self.manager.get_mcp_access(role.role_id)
        for tools in access.values():
            assert isinstance(tools, list)

    async def test_returns_empty_for_unknown_role(self):
        access = self.manager.get_mcp_access("role_nonexistent_agent_coder")
        assert access == {}

    async def test_server_tools_default_to_wildcard(self):
        role = await self._provision_role()
        access = self.manager.get_mcp_access(role.role_id)
        for tools in access.values():
            assert tools == ["*"]


class TestLoadFromDb:
    def setup_method(self):
        self.mock_session_factory, self.mock_session = _make_mock_session_factory()
        self.manager = RbacManager(session_factory=self.mock_session_factory)

    async def test_load_from_db_populates_roles(self):
        """Verify that load_from_db reads roles from the database into memory."""
        # Create a mock DB row that mimics RbacRole ORM fields
        mock_db_role = MagicMock()
        mock_db_role.role_id = "role_infra_launchpad_agent_coder"
        mock_db_role.role_type = "coder"
        mock_db_role.billing_code = "infra_launchpad"
        mock_db_role.mcp_access = {"github": ["*"], "linear": ["*"]}
        mock_db_role.model_access = ["claude-sonnet-4-5-20250929"]

        # Set up the mock execute chain: session.execute(...).scalars().all()
        mock_result = MagicMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [mock_db_role]
        mock_result.scalars.return_value = mock_scalars
        self.mock_session.execute.return_value = mock_result

        count = await self.manager.load_from_db()

        assert count == 1
        assert "role_infra_launchpad_agent_coder" in self.manager._roles
        role = self.manager._roles["role_infra_launchpad_agent_coder"]
        assert role.role_type == "coder"
        assert role.billing_code == "infra_launchpad"
        assert role.mcp_access == {"github": ["*"], "linear": ["*"]}

    async def test_load_from_db_handles_none_model_access(self):
        """Verify model_access=None from DB defaults to empty list."""
        mock_db_role = MagicMock()
        mock_db_role.role_id = "role_test_proj_agent_analyst"
        mock_db_role.role_type = "analyst"
        mock_db_role.billing_code = "test_proj"
        mock_db_role.mcp_access = {"financial_dw": ["*"]}
        mock_db_role.model_access = None

        mock_result = MagicMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [mock_db_role]
        mock_result.scalars.return_value = mock_scalars
        self.mock_session.execute.return_value = mock_result

        count = await self.manager.load_from_db()
        assert count == 1
        role = self.manager._roles["role_test_proj_agent_analyst"]
        assert role.model_access == []


class TestAgentRoleModel:
    def test_agent_role_fields(self):
        role = AgentRole(
            role_id="role_infra_launchpad_agent_orchestrator",
            role_type="orchestrator",
            billing_code="infra_launchpad",
            mcp_access={"launchpad": ["*"], "linear": ["*"]},
            model_access=["claude-sonnet-4-5-20250929"],
        )
        assert role.role_id == "role_infra_launchpad_agent_orchestrator"
        assert role.role_type == "orchestrator"
        assert role.billing_code == "infra_launchpad"
        assert role.mcp_access == {"launchpad": ["*"], "linear": ["*"]}
        assert role.model_access == ["claude-sonnet-4-5-20250929"]

    def test_agent_role_mcp_access_is_dict(self):
        role = AgentRole(
            role_id="role_test_proj_agent_coder",
            role_type="coder",
            billing_code="test_proj",
            mcp_access={"github": ["create_pr", "list_repos"]},
            model_access=["claude-sonnet-4-5-20250929"],
        )
        assert isinstance(role.mcp_access, dict)
        assert role.mcp_access["github"] == ["create_pr", "list_repos"]
