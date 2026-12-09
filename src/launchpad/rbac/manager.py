"""RBAC manager — provisions agent roles and validates access with DB persistence."""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog
from sqlalchemy import delete, select

from launchpad.db.models.shared import RbacRole
from launchpad.naming.convention import VALID_AGENT_TYPES, role_id, validate_billing_code
from launchpad.rbac.models import AgentRole

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = structlog.get_logger()


class RbacManager:
    """RBAC manager with in-memory cache backed by database persistence.

    Requires an ``async_sessionmaker`` for database access.  Roles are
    cached in ``self._roles`` for fast synchronous lookups via
    ``get_mcp_access`` and ``validate_access``, while ``provision_agent``
    and ``load_from_db`` keep the cache consistent with the database.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._roles: dict[str, AgentRole] = {}

    # ------------------------------------------------------------------
    # Public: provisioning & lifecycle
    # ------------------------------------------------------------------

    async def provision_agent(
        self,
        billing_code: str,
        agent_type: str,
        model: str,
        budget: float,
        mcp_servers: list[str],
        sponsor: str,
    ) -> AgentRole:
        """Create and register an AgentRole, persisting it to the database.

        Args:
            billing_code: Validated billing code (bu_project).
            agent_type: One of the VALID_AGENT_TYPES.
            model: LLM model identifier.
            budget: Monthly budget cap (USD).
            mcp_servers: List of MCP server names the agent can access.
            sponsor: Email of the human sponsor.

        Returns:
            The newly created AgentRole.

        Raises:
            ValueError: If billing_code or agent_type is invalid.
        """
        if not validate_billing_code(billing_code):
            msg = f"Invalid billing_code: {billing_code!r}"
            logger.warning("role_provision_invalid_input", error=msg)
            raise ValueError(msg)
        if agent_type not in VALID_AGENT_TYPES:
            msg = f"agent_type must be one of {sorted(VALID_AGENT_TYPES)}, got {agent_type!r}"
            logger.warning("role_provision_invalid_input", error=msg)
            raise ValueError(msg)

        rid = role_id(billing_code, agent_type)
        mcp_access = {server: ["*"] for server in mcp_servers}

        role = AgentRole(
            role_id=rid,
            role_type=agent_type,
            billing_code=billing_code,
            mcp_access=mcp_access,
            model_access=[model],
        )
        self._roles[rid] = role
        await self._persist_role(role)
        logger.info("role_provisioned", role_id=rid, role_type=agent_type, billing_code=billing_code)
        return role

    async def load_from_db(self) -> int:
        """Load all roles from the database into the in-memory cache.

        Returns the number of roles loaded.  Existing in-memory roles with
        the same ``role_id`` are overwritten; roles not in the database are
        preserved.
        """
        async with self._session_factory() as session:
            result = await session.execute(select(RbacRole))
            rows = result.scalars().all()

        count = 0
        for db_role in rows:
            agent_role = AgentRole(
                role_id=db_role.role_id,
                role_type=db_role.role_type,
                billing_code=db_role.billing_code,
                mcp_access=db_role.mcp_access,
                model_access=db_role.model_access if db_role.model_access is not None else [],
            )
            self._roles[agent_role.role_id] = agent_role
            count += 1
        logger.info("roles_loaded_from_db", count=count)
        return count

    async def delete_role(self, role_id: str) -> bool:
        """Delete a role from the database and in-memory cache.

        Returns True if the role was found and deleted, False otherwise.
        """
        async with self._session_factory() as session:
            result = await session.execute(select(RbacRole).where(RbacRole.role_id == role_id))
            db_role = result.scalar_one_or_none()
            if db_role is None:
                return False
            await session.execute(delete(RbacRole).where(RbacRole.role_id == role_id))
            await session.commit()

        self._roles.pop(role_id, None)
        return True

    # ------------------------------------------------------------------
    # Public: synchronous lookups (from in-memory cache)
    # ------------------------------------------------------------------

    def get_mcp_access(self, rid: str) -> dict[str, list[str]]:
        """Return the server -> tools map for a given role_id.

        Returns an empty dict if the role is not found.
        """
        role = self._roles.get(rid)
        if role is None:
            return {}
        return dict(role.mcp_access)

    def validate_access(self, rid: str, server_name: str, tool_name: str | None = None) -> bool:
        """Check whether a role has access to a given MCP server (and optionally a tool).

        Returns False if the role doesn't exist or the server is not in mcp_access.
        When tool_name is provided, access is granted if the server's tool list
        contains "*" (wildcard) or the specific tool name.
        """
        role = self._roles.get(rid)
        if role is None:
            return False
        if server_name not in role.mcp_access:
            return False
        if tool_name is not None:
            allowed = role.mcp_access[server_name]
            return "*" in allowed or tool_name in allowed
        return True

    # ------------------------------------------------------------------
    # Private: persistence
    # ------------------------------------------------------------------

    async def _persist_role(self, role: AgentRole) -> None:
        """Write an AgentRole to the database via upsert (merge)."""
        db_role = RbacRole(
            role_id=role.role_id,
            role_type=role.role_type,
            billing_code=role.billing_code,
            mcp_access=role.mcp_access,
            model_access=role.model_access,
        )
        async with self._session_factory() as session:
            await session.merge(db_role)
            await session.commit()
