"""Tests for launchpad.mcp_servers.launchpad_server -- Launchpad MCP Server tools.

Tests each of the 5 MCP tools by mocking the database session and
calling the underlying tool functions directly via `tool.fn(...)`.
No real MCP server is started.

FastMCP `@mcp.tool()` wraps functions in `FunctionTool` objects.
The original async function is accessible via the `.fn` attribute.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp.exceptions import ToolError


# ---------------------------------------------------------------------------
# Helpers to build mock sessions and query results
# ---------------------------------------------------------------------------
def _mock_session_with_result(scalar_value):
    """Create a mock async session that returns the given scalar value.

    The session supports `async with session:` and `session.execute()`.
    """
    mock_session = AsyncMock()
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=None)

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = scalar_value
    mock_result.scalar_one.return_value = scalar_value
    mock_session.execute.return_value = mock_result
    return mock_session


def _mock_agent(
    agent_id: str = "agent-alpha-coder",
    billing_code: str = "PROJ-001",
    agent_type: str = "coder",
    model_default: str = "claude-sonnet-4-20250514",
    budget_monthly_usd: float = 500.0,
    mcp_servers: list[str] | None = None,
    status: str = "active",
    litellm_key_id: str | None = None,
    created_at: datetime | None = None,
):
    """Create a mock AgentIdentity object."""
    agent = MagicMock()
    agent.id = agent_id
    agent.billing_code = billing_code
    agent.agent_type = agent_type
    agent.model_default = model_default
    agent.budget_monthly_usd = budget_monthly_usd
    agent.mcp_servers = mcp_servers or ["github", "launchpad"]
    agent.status = status
    agent.litellm_key_id = litellm_key_id
    agent.created_at = created_at or datetime(2026, 1, 15, 10, 0, 0, tzinfo=UTC)
    return agent


def _mock_budget(
    billing_code: str = "PROJ-001",
    budget_type: str = "ai_tokens",
    amount_usd: float = 1000.0,
):
    """Create a mock Budget object."""
    budget = MagicMock()
    budget.billing_code = billing_code
    budget.budget_type = budget_type
    budget.amount_usd = amount_usd
    return budget


def _mock_project(
    billing_code: str = "PROJ-001",
    project_yaml: dict | None = None,
):
    """Create a mock Project object."""
    project = MagicMock()
    project.billing_code = billing_code
    project.project_yaml = project_yaml or {
        "project": {"name": "Test Project", "billing_code": "PROJ-001"},
        "agents": [{"id": "agent-alpha-coder", "type": "coder"}],
    }
    return project


# ---------------------------------------------------------------------------
# Tool 1: identity.whoami
# ---------------------------------------------------------------------------
class TestIdentityWhoami:
    @pytest.mark.asyncio
    @patch("launchpad.mcp_servers.launchpad_server._get_session")
    async def test_whoami_found(self, mock_get_session):
        """Returns agent identity record when agent exists."""
        from launchpad.mcp_servers.launchpad_server import identity_whoami

        agent = _mock_agent()
        mock_session = _mock_session_with_result(agent)
        mock_get_session.return_value = mock_session

        result = await identity_whoami.fn(agent_id="agent-alpha-coder")

        assert result["agent_id"] == "agent-alpha-coder"
        assert result["billing_code"] == "PROJ-001"
        assert result["agent_type"] == "coder"
        assert result["model"] == "claude-sonnet-4-20250514"
        assert result["budget_monthly_usd"] == 500.0
        assert result["mcp_servers"] == ["github", "launchpad"]
        assert result["status"] == "active"
        assert result["created_at"] is not None

    @pytest.mark.asyncio
    @patch("launchpad.mcp_servers.launchpad_server._get_session")
    async def test_whoami_not_found(self, mock_get_session):
        """Raises ToolError when agent does not exist."""
        from launchpad.mcp_servers.launchpad_server import identity_whoami

        mock_session = _mock_session_with_result(None)
        mock_get_session.return_value = mock_session

        with pytest.raises(ToolError, match="Agent not found"):
            await identity_whoami.fn(agent_id="nonexistent-agent")


# ---------------------------------------------------------------------------
# Tool 2: budget.check
# ---------------------------------------------------------------------------
class TestBudgetCheck:
    @pytest.mark.asyncio
    @patch("launchpad.mcp_servers.launchpad_server._get_session")
    async def test_budget_check_with_budget(self, mock_get_session):
        """Returns budget status when budget exists."""
        from launchpad.mcp_servers.launchpad_server import budget_check

        budget = _mock_budget(amount_usd=1000.0)

        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=None)

        # First execute: budget query -> returns budget
        budget_result = MagicMock()
        budget_result.scalar_one_or_none.return_value = budget

        # Second execute: cost SUM query -> returns 250.0
        cost_result = MagicMock()
        cost_result.scalar_one.return_value = 250.0

        mock_session.execute.side_effect = [budget_result, cost_result]
        mock_get_session.return_value = mock_session

        result = await budget_check.fn(billing_code="PROJ-001")

        assert result["billing_code"] == "PROJ-001"
        assert result["limit_usd"] == 1000.0
        assert result["spent_usd"] == 250.0
        assert result["remaining_usd"] == 750.0
        assert result["pct_consumed"] == 25.0

    @pytest.mark.asyncio
    @patch("launchpad.mcp_servers.launchpad_server._get_session")
    async def test_budget_check_no_budget(self, mock_get_session):
        """Raises ToolError when no budget found."""
        from launchpad.mcp_servers.launchpad_server import budget_check

        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=None)

        budget_result = MagicMock()
        budget_result.scalar_one_or_none.return_value = None
        mock_session.execute.return_value = budget_result
        mock_get_session.return_value = mock_session

        with pytest.raises(ToolError, match="No ai_tokens budget found"):
            await budget_check.fn(billing_code="NONEXISTENT")

    @pytest.mark.asyncio
    @patch("launchpad.mcp_servers.launchpad_server._get_session")
    async def test_budget_check_with_agent_filter(self, mock_get_session):
        """When agent_id is provided, cost query filters by agent."""
        from launchpad.mcp_servers.launchpad_server import budget_check

        budget = _mock_budget(amount_usd=500.0)

        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=None)

        budget_result = MagicMock()
        budget_result.scalar_one_or_none.return_value = budget

        cost_result = MagicMock()
        cost_result.scalar_one.return_value = 100.0

        mock_session.execute.side_effect = [budget_result, cost_result]
        mock_get_session.return_value = mock_session

        result = await budget_check.fn(billing_code="PROJ-001", agent_id="agent-alpha-coder")

        assert result["spent_usd"] == 100.0
        assert result["remaining_usd"] == 400.0
        # Verify execute was called twice (budget + cost with agent filter)
        assert mock_session.execute.call_count == 2


# ---------------------------------------------------------------------------
# Tool 3: budget.record_cost
# ---------------------------------------------------------------------------
class TestBudgetRecordCost:
    @pytest.mark.asyncio
    @patch("launchpad.mcp_servers.launchpad_server._get_session")
    async def test_record_cost_creates_entry(self, mock_get_session):
        """Creates a CostEntry record and returns confirmation."""
        from launchpad.mcp_servers.launchpad_server import budget_record_cost

        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=None)

        # After refresh, entry.id should be set
        async def mock_refresh(entry):
            entry.id = 42

        mock_session.refresh.side_effect = mock_refresh
        mock_get_session.return_value = mock_session

        result = await budget_record_cost.fn(
            billing_code="PROJ-001",
            agent_id="agent-alpha-coder",
            amount_usd=1.50,
            model_name="claude-sonnet-4-20250514",
        )

        assert result["id"] == 42
        assert result["billing_code"] == "PROJ-001"
        assert result["amount_usd"] == 1.50
        assert "timestamp" in result

        # Verify session.add was called with a CostEntry
        mock_session.add.assert_called_once()
        added_entry = mock_session.add.call_args[0][0]
        assert added_entry.billing_code == "PROJ-001"
        assert added_entry.agent_identity_id == "agent-alpha-coder"
        assert float(added_entry.amount_usd) == 1.50

        # Verify commit was called
        mock_session.commit.assert_called_once()


# ---------------------------------------------------------------------------
# Tool 4: project.get_config
# ---------------------------------------------------------------------------
class TestProjectGetConfig:
    @pytest.mark.asyncio
    @patch("launchpad.mcp_servers.launchpad_server._get_session")
    async def test_get_config_found(self, mock_get_session):
        """Returns project YAML when project exists."""
        from launchpad.mcp_servers.launchpad_server import project_get_config

        project = _mock_project()
        mock_session = _mock_session_with_result(project)
        mock_get_session.return_value = mock_session

        result = await project_get_config.fn(billing_code="PROJ-001")

        assert result["project"]["name"] == "Test Project"
        assert result["project"]["billing_code"] == "PROJ-001"
        assert len(result["agents"]) == 1

    @pytest.mark.asyncio
    @patch("launchpad.mcp_servers.launchpad_server._get_session")
    async def test_get_config_not_found(self, mock_get_session):
        """Raises ToolError when project not found."""
        from launchpad.mcp_servers.launchpad_server import project_get_config

        mock_session = _mock_session_with_result(None)
        mock_get_session.return_value = mock_session

        with pytest.raises(ToolError, match="Project not found"):
            await project_get_config.fn(billing_code="NONEXISTENT")


# ---------------------------------------------------------------------------
# Tool 5: identity.provision_litellm_key
# ---------------------------------------------------------------------------
class TestIdentityProvisionLitellmKey:
    @pytest.mark.asyncio
    @patch("launchpad.litellm.key_manager.provision_key")
    @patch("launchpad.mcp_servers.launchpad_server._get_session")
    async def test_provision_key_new(self, mock_get_session, mock_provision_key):
        """Provisions a new key when agent has no existing key."""
        from launchpad.mcp_servers.launchpad_server import identity_provision_litellm_key

        agent = _mock_agent(litellm_key_id=None)

        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=None)

        agent_result = MagicMock()
        agent_result.scalar_one_or_none.return_value = agent
        mock_session.execute.return_value = agent_result
        mock_get_session.return_value = mock_session

        mock_provision_key.return_value = {"key": "sk-new-key-123"}

        result = await identity_provision_litellm_key.fn(agent_id="agent-alpha-coder")

        assert result["agent_id"] == "agent-alpha-coder"
        assert result["key_provisioned"] is True
        assert result["key_alias"] == "agent-alpha-coder"

        # Verify provision_key was called
        mock_provision_key.assert_called_once()
        call_args = mock_provision_key.call_args[0][0]
        assert call_args.role_id == "agent-alpha-coder"
        assert call_args.team_id == "PROJ-001"
        assert call_args.budget_monthly_usd == 500.0

        # Verify commit was called to save key_id
        mock_session.commit.assert_called_once()

    @pytest.mark.asyncio
    @patch("launchpad.litellm.key_manager.provision_key")
    @patch("launchpad.mcp_servers.launchpad_server._get_session")
    async def test_provision_key_already_exists(self, mock_get_session, mock_provision_key):
        """Returns existing key info without provisioning when key already exists."""
        from launchpad.mcp_servers.launchpad_server import identity_provision_litellm_key

        agent = _mock_agent(litellm_key_id="sk-existing-key-456")

        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=None)

        agent_result = MagicMock()
        agent_result.scalar_one_or_none.return_value = agent
        mock_session.execute.return_value = agent_result
        mock_get_session.return_value = mock_session

        result = await identity_provision_litellm_key.fn(agent_id="agent-alpha-coder")

        assert result["agent_id"] == "agent-alpha-coder"
        assert result["key_provisioned"] is False
        assert result["existing_key_id"] == "sk-existing-key-456"

        # Verify provision_key was NOT called
        mock_provision_key.assert_not_called()

    @pytest.mark.asyncio
    @patch("launchpad.mcp_servers.launchpad_server._get_session")
    async def test_provision_key_agent_not_found(self, mock_get_session):
        """Raises ToolError when agent not found."""
        from launchpad.mcp_servers.launchpad_server import identity_provision_litellm_key

        mock_session = _mock_session_with_result(None)
        mock_get_session.return_value = mock_session

        with pytest.raises(ToolError, match="Agent not found"):
            await identity_provision_litellm_key.fn(agent_id="nonexistent")


# ---------------------------------------------------------------------------
# MCP Server registration
# ---------------------------------------------------------------------------
class TestMcpServerRegistration:
    def test_mcp_server_has_correct_name(self):
        """MCP server is named 'Launchpad'."""
        from launchpad.mcp_servers.launchpad_server import mcp

        assert mcp.name == "Launchpad"

    def test_mcp_server_has_5_tools(self):
        """MCP server has exactly 5 registered tools."""
        from launchpad.mcp_servers.launchpad_server import mcp

        tools = mcp._tool_manager._tools
        assert len(tools) == 5
        expected_names = {
            "identity.whoami",
            "budget.check",
            "budget.record_cost",
            "project.get_config",
            "identity.provision_litellm_key",
        }
        assert set(tools.keys()) == expected_names
