"""Tests for launchpad.mcp_servers.registry — MCP server registry.

Covers: default servers, module-level API, DB refresh merge, TTL-based caching,
health checks via HTTP, and extended McpServerInfo fields.
"""

from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
import respx

from launchpad.mcp_servers.registry import (
    McpServerInfo,
    McpServerRegistry,
    get_known_servers,
    is_known_server,
)


class TestDefaultServers:
    def test_default_servers_match_expected(self):
        registry = McpServerRegistry()
        servers = registry.get_known_servers()
        expected = {
            "github",
            "linear",
            "notion",
            "slack",
            "launchpad",
            "observability",
            "k8s_events_eks",
            "k8s_events_rke2",
            "argocd",
            "infisical",
            "knowledge_graph",
            "financial_dw",
        }
        assert servers == expected

    def test_is_known_server_true(self):
        registry = McpServerRegistry()
        assert registry.is_known("github") is True

    def test_is_known_server_false(self):
        registry = McpServerRegistry()
        assert registry.is_known("totally_unknown") is False

    def test_get_known_servers_returns_set(self):
        registry = McpServerRegistry()
        result = registry.get_known_servers()
        assert isinstance(result, set)
        assert all(isinstance(s, str) for s in result)

    def test_get_server_returns_metadata(self):
        registry = McpServerRegistry()
        info = registry.get_server("github")
        assert info is not None
        assert isinstance(info, McpServerInfo)
        assert info.name == "github"
        assert info.type == "integration"
        assert info.status == "active"

    def test_get_server_returns_none_for_unknown(self):
        registry = McpServerRegistry()
        assert registry.get_server("nonexistent") is None

    def test_list_by_type_filters(self):
        registry = McpServerRegistry()

        integrations = registry.list_by_type("integration")
        assert len(integrations) == 4
        names = {s.name for s in integrations}
        assert names == {"github", "linear", "notion", "slack"}

        operations = registry.list_by_type("operations")
        assert len(operations) == 5
        names = {s.name for s in operations}
        assert names == {"observability", "k8s_events_eks", "k8s_events_rke2", "argocd", "infisical"}

        data_servers = registry.list_by_type("data")
        assert len(data_servers) == 2
        names = {s.name for s in data_servers}
        assert names == {"knowledge_graph", "financial_dw"}

        platform = registry.list_by_type("platform")
        assert len(platform) == 1
        assert platform[0].name == "launchpad"


class TestModuleLevelApi:
    def test_get_known_servers_sync(self):
        servers = get_known_servers()
        assert isinstance(servers, set)
        assert len(servers) == 12
        assert "github" in servers

    def test_is_known_server_sync(self):
        assert is_known_server("github") is True
        assert is_known_server("nonexistent") is False


class TestRefreshFromDb:
    def _make_mock_session_factory(self):
        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=None)
        mock_session_factory = MagicMock(return_value=mock_session)
        return mock_session_factory, mock_session

    @pytest.mark.asyncio
    async def test_refresh_from_db_loads_servers(self):
        mock_factory, mock_session = self._make_mock_session_factory()

        # Mock a new server from DB with extended fields
        mock_row = MagicMock()
        mock_row.name = "pagerduty"
        mock_row.type = "integration"
        mock_row.status = "active"
        mock_row.url = "http://pagerduty:8200"
        mock_row.transport = "sse"
        mock_row.auth_method = "api_key"
        mock_row.capabilities = {"alerts": True}

        mock_result = MagicMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [mock_row]
        mock_result.scalars.return_value = mock_scalars
        mock_session.execute.return_value = mock_result

        registry = McpServerRegistry(session_factory=mock_factory)
        count = await registry.refresh_from_db()

        assert count == 1
        assert registry.is_known("pagerduty") is True
        info = registry.get_server("pagerduty")
        assert info is not None
        assert info.type == "integration"
        assert info.url == "http://pagerduty:8200"
        assert info.transport == "sse"
        assert info.auth_method == "api_key"
        assert info.capabilities == {"alerts": True}

    @pytest.mark.asyncio
    async def test_refresh_from_db_merges_with_defaults(self):
        mock_factory, mock_session = self._make_mock_session_factory()

        mock_row = MagicMock()
        mock_row.name = "new_server"
        mock_row.type = "data"
        mock_row.status = "active"
        mock_row.url = "http://new:9000"
        mock_row.transport = "sse"
        mock_row.auth_method = "token"
        mock_row.capabilities = None

        mock_result = MagicMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [mock_row]
        mock_result.scalars.return_value = mock_scalars
        mock_session.execute.return_value = mock_result

        registry = McpServerRegistry(session_factory=mock_factory)
        await registry.refresh_from_db()

        # Defaults still present
        assert registry.is_known("github") is True
        assert registry.is_known("slack") is True
        # New DB server also present
        assert registry.is_known("new_server") is True
        assert len(registry.get_known_servers()) == 13  # 12 defaults + 1 new

    @pytest.mark.asyncio
    async def test_refresh_without_session_factory_returns_zero(self):
        registry = McpServerRegistry(session_factory=None)
        count = await registry.refresh_from_db()
        assert count == 0
        # Defaults still present
        assert len(registry.get_known_servers()) == 12


class TestGetServerCheckedTtl:
    """Test TTL-based cache refresh via get_server_checked."""

    @pytest.mark.asyncio
    async def test_get_server_checked_triggers_refresh_on_expired_ttl(self):
        """When TTL expires, get_server_checked calls refresh_from_db."""
        mock_factory, mock_session = TestRefreshFromDb()._make_mock_session_factory()

        # Return empty DB result for refresh
        mock_result = MagicMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = []
        mock_result.scalars.return_value = mock_scalars
        mock_session.execute.return_value = mock_result

        registry = McpServerRegistry(session_factory=mock_factory, cache_ttl_seconds=0)

        # First call should trigger refresh (last_refresh is 0.0)
        result = await registry.get_server_checked("github")
        assert result is not None
        assert result.name == "github"
        assert mock_session.execute.call_count == 1

    @pytest.mark.asyncio
    async def test_get_server_checked_no_refresh_within_ttl(self):
        """Within TTL window, get_server_checked returns cached data without refresh."""
        mock_factory, mock_session = TestRefreshFromDb()._make_mock_session_factory()

        # Return empty DB result for initial refresh
        mock_result = MagicMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = []
        mock_result.scalars.return_value = mock_scalars
        mock_session.execute.return_value = mock_result

        registry = McpServerRegistry(session_factory=mock_factory, cache_ttl_seconds=300)

        # Force an initial refresh to set _last_refresh
        await registry.refresh_from_db()
        assert mock_session.execute.call_count == 1

        # Second call within TTL should NOT refresh
        result = await registry.get_server_checked("github")
        assert result is not None
        assert mock_session.execute.call_count == 1  # No additional call

    @pytest.mark.asyncio
    async def test_get_server_checked_refreshes_after_ttl_expires(self):
        """After TTL expires, get_server_checked triggers a new refresh."""
        mock_factory, mock_session = TestRefreshFromDb()._make_mock_session_factory()

        # Return empty DB result for refresh
        mock_result = MagicMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = []
        mock_result.scalars.return_value = mock_scalars
        mock_session.execute.return_value = mock_result

        registry = McpServerRegistry(session_factory=mock_factory, cache_ttl_seconds=0)

        # First call triggers refresh
        await registry.get_server_checked("github")
        assert mock_session.execute.call_count == 1

        # Simulate TTL expiry by resetting _last_refresh to the past
        registry._last_refresh = 0.0

        # Second call should trigger refresh again
        await registry.get_server_checked("github")
        assert mock_session.execute.call_count == 2


class TestHealthCheck:
    """Test HTTP health check probing."""

    @pytest.mark.asyncio
    @respx.mock
    async def test_health_check_success(self):
        """Health check returns True for 200 response."""
        registry = McpServerRegistry()
        registry._servers["test_server"] = McpServerInfo(
            name="test_server",
            type="platform",
            url="http://test-server:8100",
        )

        respx.get("http://test-server:8100/health").mock(
            return_value=httpx.Response(200)
        )

        result = await registry.health_check("test_server")
        assert result is True

    @pytest.mark.asyncio
    @respx.mock
    async def test_health_check_failure_status(self):
        """Health check returns False for non-200 response."""
        registry = McpServerRegistry()
        registry._servers["test_server"] = McpServerInfo(
            name="test_server",
            type="platform",
            url="http://test-server:8100",
        )

        respx.get("http://test-server:8100/health").mock(
            return_value=httpx.Response(500)
        )

        result = await registry.health_check("test_server")
        assert result is False

    @pytest.mark.asyncio
    async def test_health_check_no_url(self):
        """Health check returns False for server without URL."""
        registry = McpServerRegistry()
        # Default servers have no URL
        result = await registry.health_check("github")
        assert result is False

    @pytest.mark.asyncio
    async def test_health_check_unknown_server(self):
        """Health check returns False for unknown server."""
        registry = McpServerRegistry()
        result = await registry.health_check("nonexistent")
        assert result is False

    @pytest.mark.asyncio
    @respx.mock
    async def test_health_check_request_error(self):
        """Health check returns False on connection error."""
        registry = McpServerRegistry()
        registry._servers["test_server"] = McpServerInfo(
            name="test_server",
            type="platform",
            url="http://unreachable:8100",
        )

        respx.get("http://unreachable:8100/health").mock(
            side_effect=httpx.ConnectError("Connection refused")
        )

        result = await registry.health_check("test_server")
        assert result is False


class TestExtendedServerInfo:
    """Test extended McpServerInfo fields."""

    def test_extended_fields_defaults(self):
        """McpServerInfo has sensible defaults for extended fields."""
        info = McpServerInfo(name="test", type="platform")
        assert info.url == ""
        assert info.transport == "sse"
        assert info.auth_method == ""
        assert info.capabilities is None

    def test_extended_fields_set(self):
        """McpServerInfo carries url, transport, auth_method, capabilities."""
        info = McpServerInfo(
            name="test",
            type="platform",
            url="http://localhost:8100",
            transport="streamable_http",
            auth_method="bearer_token",
            capabilities={"tools": ["whoami", "budget.check"]},
        )
        assert info.url == "http://localhost:8100"
        assert info.transport == "streamable_http"
        assert info.auth_method == "bearer_token"
        assert info.capabilities == {"tools": ["whoami", "budget.check"]}

    def test_frozen_dataclass(self):
        """McpServerInfo is frozen (immutable)."""
        info = McpServerInfo(name="test", type="platform")
        with pytest.raises(AttributeError):
            info.name = "changed"  # type: ignore[misc]
