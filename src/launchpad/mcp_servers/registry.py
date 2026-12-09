"""Single source of truth for known MCP servers.

Two-tier design:
- Hardcoded defaults for use without DB (dry-run, tests, bootstrap)
- DB refresh via ``shared.mcp_registry`` table when application is initialized

Enhanced with:
- TTL-based cache that auto-refreshes from DB when expired
- Health check probing for server URLs
- Extended McpServerInfo with url, transport, auth_method, capabilities
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import httpx
import structlog
from sqlalchemy import select

from launchpad.db.models.shared import McpRegistry

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = structlog.get_logger()


@dataclass(frozen=True)
class McpServerInfo:
    """Metadata for a known MCP server."""

    name: str
    type: str  # integration, operations, data, platform
    status: str = "active"
    url: str = ""
    transport: str = "sse"
    auth_method: str = ""
    capabilities: dict[str, Any] | None = field(default=None)


# ---------------------------------------------------------------------------
# Default servers — matches the set previously in validator.py
# ---------------------------------------------------------------------------
_DEFAULT_SERVERS: dict[str, McpServerInfo] = {
    "github": McpServerInfo(name="github", type="integration"),
    "linear": McpServerInfo(name="linear", type="integration"),
    "notion": McpServerInfo(name="notion", type="integration"),
    "slack": McpServerInfo(name="slack", type="integration"),
    "launchpad": McpServerInfo(name="launchpad", type="platform"),
    "observability": McpServerInfo(name="observability", type="operations"),
    "k8s_events_eks": McpServerInfo(name="k8s_events_eks", type="operations"),
    "k8s_events_rke2": McpServerInfo(name="k8s_events_rke2", type="operations"),
    "argocd": McpServerInfo(name="argocd", type="operations"),
    "infisical": McpServerInfo(name="infisical", type="operations"),
    "knowledge_graph": McpServerInfo(name="knowledge_graph", type="data"),
    "financial_dw": McpServerInfo(name="financial_dw", type="data"),
}


class McpServerRegistry:
    """In-memory MCP server registry backed by optional DB refresh.

    Supports TTL-based caching: ``get_server_checked`` automatically refreshes
    from the database when the cache TTL expires.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        cache_ttl_seconds: int = 300,
    ) -> None:
        self._session_factory = session_factory
        self._servers: dict[str, McpServerInfo] = dict(_DEFAULT_SERVERS)
        self._cache_ttl = cache_ttl_seconds
        self._last_refresh: float = 0.0

    async def refresh_from_db(self) -> int:
        """Load servers from ``shared.mcp_registry`` and merge with defaults.

        Returns the number of servers loaded from the database.
        """
        if self._session_factory is None:
            logger.warning("mcp_registry_no_db", msg="No session factory configured, skipping DB refresh")
            return 0

        async with self._session_factory() as session:
            result = await session.execute(select(McpRegistry))
            rows = result.scalars().all()

        count = 0
        for row in rows:
            self._servers[row.name] = McpServerInfo(
                name=row.name,
                type=row.type,
                status=row.status,
                url=row.url,
                transport=row.transport,
                auth_method=row.auth_method,
                capabilities=row.capabilities,
            )
            count += 1

        self._last_refresh = time.monotonic()
        logger.info("mcp_registry_refreshed", db_count=count, total=len(self._servers))
        return count

    async def get_server_checked(self, name: str) -> McpServerInfo | None:
        """Return server metadata, refreshing from DB if TTL has expired.

        This is the preferred method when a database session factory is configured,
        as it ensures the registry stays up-to-date without manual refresh calls.
        """
        if time.monotonic() - self._last_refresh > self._cache_ttl:
            await self.refresh_from_db()
        return self._servers.get(name)

    async def health_check(self, name: str) -> bool:
        """Probe a server's /health endpoint and return True if status 200.

        Returns False if the server is not found, has no URL, or the probe fails.
        """
        server = self._servers.get(name)
        if server is None or not server.url:
            return False

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(5.0)) as client:
                response = await client.get(f"{server.url}/health")
                return response.status_code == 200
        except httpx.RequestError:
            logger.warning("mcp_health_check_failed", server=name, reason="request_error")
            return False

    async def health_check_all(self) -> dict[str, bool]:
        """Run health checks for all servers that have URLs.

        Returns a dict mapping server name to health status (True/False).
        """
        results: dict[str, bool] = {}
        for name, server in self._servers.items():
            if server.url:
                results[name] = await self.health_check(name)
        return results

    def get_known_servers(self) -> set[str]:
        """Return the set of all known server names."""
        return set(self._servers)

    def is_known(self, name: str) -> bool:
        """Check whether a server name is in the registry."""
        return name in self._servers

    def get_server(self, name: str) -> McpServerInfo | None:
        """Return full metadata for a server, or ``None`` if unknown."""
        return self._servers.get(name)

    def list_by_type(self, server_type: str) -> list[McpServerInfo]:
        """Return all servers matching the given type."""
        return [s for s in self._servers.values() if s.type == server_type]


# ---------------------------------------------------------------------------
# Module-level singleton + sync convenience API
# ---------------------------------------------------------------------------
_registry = McpServerRegistry()


def get_known_servers() -> set[str]:
    """Return the set of all known MCP server names (sync, no DB required)."""
    return _registry.get_known_servers()


def is_known_server(name: str) -> bool:
    """Check whether a server name is known (sync, no DB required)."""
    return _registry.is_known(name)


async def get_server_checked(name: str) -> McpServerInfo | None:
    """Return server metadata via the module-level registry with TTL refresh."""
    return await _registry.get_server_checked(name)


async def initialize_registry(session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Wire the module-level registry to the database and refresh."""
    global _registry
    _registry = McpServerRegistry(session_factory=session_factory)
    await _registry.refresh_from_db()
