"""Identity lifecycle management — TTL enforcement, key rotation, deprovisioning.

Manages the lifecycle of agent identities: detecting expired identities,
applying grace periods before deprovisioning, cascading deprovision (block
key + delete RBAC role + mark status), and key rotation via KeyProvider.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import structlog
from sqlalchemy import select

from launchpad.db.models.shared import AgentIdentity

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from launchpad.guardrails.audit_logger import AuditLogger
    from launchpad.guardrails.protocols import KeyProvider

logger = structlog.get_logger()


class IdentityLifecycleManager:
    """Manages agent identity TTL, key rotation, and cascading deprovisioning.

    All key operations delegate to a ``KeyProvider`` protocol instance —
    no direct HTTP or LiteLLM calls in this module.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        key_provider: KeyProvider,
        grace_period_hours: int = 1,
        audit_logger: AuditLogger | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._key_provider = key_provider
        self._grace_period = timedelta(hours=grace_period_hours)
        self._audit_logger = audit_logger

    async def check_expired_identities(self) -> list[str]:
        """Detect and process expired agent identities.

        - Active identities past ``expires_at`` are marked "expiring".
        - Identities already "expiring" past the grace period are deprovisioned.

        Returns:
            List of agent_ids that were fully deprovisioned.
        """
        now = datetime.now(UTC)
        deprovisioned: list[str] = []

        async with self._session_factory() as session:
            # Find active identities past their expiry.
            stmt = select(AgentIdentity).where(
                AgentIdentity.expires_at <= now,
                AgentIdentity.status.in_(["active", "expiring"]),
            )
            result = await session.execute(stmt)
            expired = result.scalars().all()

        for identity in expired:
            if identity.status == "active":
                await self._mark_expiring(identity.id)
                logger.info(
                    "identity_marked_expiring",
                    agent_id=identity.id,
                    expires_at=str(identity.expires_at),
                )
            elif identity.status == "expiring":
                # Only deprovision if past grace period.
                grace_deadline = identity.expires_at + self._grace_period
                if now >= grace_deadline:
                    await self.deprovision(identity.id)
                    deprovisioned.append(identity.id)
                else:
                    logger.debug(
                        "identity_in_grace_period",
                        agent_id=identity.id,
                        grace_deadline=str(grace_deadline),
                    )

        return deprovisioned

    async def deprovision(self, agent_id: str) -> None:
        """Cascade deprovision an agent identity.

        Steps (best-effort — each step continues even if a prior step fails):
        1. Block LiteLLM key (preserves audit trail).
        2. Delete RBAC role.
        3. Mark identity status as "deprovisioned".
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(AgentIdentity).where(AgentIdentity.id == agent_id)
            )
            identity = result.scalar_one_or_none()

        if identity is None:
            logger.warning("deprovision_agent_not_found", agent_id=agent_id)
            return

        # Step 1: Block LiteLLM key.
        if identity.litellm_key_id:
            try:
                await self._key_provider.block_key(identity.litellm_key_id, "deprovisioned")
                logger.info("deprovision_key_blocked", agent_id=agent_id, key_id=identity.litellm_key_id)
            except Exception:
                logger.warning(
                    "deprovision_block_key_failed",
                    agent_id=agent_id,
                    key_id=identity.litellm_key_id,
                    exc_info=True,
                )

        # Step 2: Delete RBAC role (lazy import to avoid circular imports).
        role_id = f"role_{identity.billing_code}_agent_{identity.agent_type}"
        try:
            from launchpad.rbac.manager import RbacManager

            rbac = RbacManager(session_factory=self._session_factory)
            deleted = await rbac.delete_role(role_id)
            if deleted:
                logger.info("deprovision_rbac_deleted", agent_id=agent_id, role_id=role_id)
            else:
                logger.debug("deprovision_rbac_not_found", agent_id=agent_id, role_id=role_id)
        except Exception:
            logger.warning(
                "deprovision_rbac_delete_failed",
                agent_id=agent_id,
                role_id=role_id,
                exc_info=True,
            )

        # Step 3: Mark identity as deprovisioned.
        try:
            await self._mark_deprovisioned(agent_id)
            logger.info("identity_deprovisioned", agent_id=agent_id)
        except Exception:
            logger.warning(
                "deprovision_status_update_failed",
                agent_id=agent_id,
                exc_info=True,
            )

        # Optional: audit log.
        if self._audit_logger is not None:
            from launchpad.guardrails.audit_logger import AuditEvent

            await self._audit_logger.log(
                AuditEvent(
                    actor_id="system",
                    actor_type="system",
                    action="identity_deprovisioned",
                    billing_code=identity.billing_code,
                    target_resource=agent_id,
                    details={"role_id": role_id, "had_key": identity.litellm_key_id is not None},
                )
            )

    async def rotate_key(self, agent_id: str) -> str:
        """Rotate the LiteLLM key for an agent identity.

        Delegates to ``KeyProvider.rotate_key`` — no direct HTTP calls.

        Returns:
            The new key identifier.

        Raises:
            ValueError: If the agent has no litellm_key_id.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(AgentIdentity).where(AgentIdentity.id == agent_id)
            )
            identity = result.scalar_one_or_none()

        if identity is None:
            msg = f"Agent {agent_id!r} not found"
            raise ValueError(msg)

        if not identity.litellm_key_id:
            msg = f"Agent {agent_id!r} has no litellm_key_id"
            raise ValueError(msg)

        new_key = await self._key_provider.rotate_key(identity.litellm_key_id)

        # Update the identity's key reference if it changed.
        if new_key != identity.litellm_key_id:
            async with self._session_factory() as session:
                result = await session.execute(
                    select(AgentIdentity).where(AgentIdentity.id == agent_id)
                )
                agent = result.scalar_one()
                agent.litellm_key_id = new_key
                await session.merge(agent)
                await session.commit()

        logger.info(
            "key_rotated",
            agent_id=agent_id,
            old_key=identity.litellm_key_id,
            new_key=new_key,
        )

        if self._audit_logger is not None:
            from launchpad.guardrails.audit_logger import AuditEvent

            await self._audit_logger.log(
                AuditEvent(
                    actor_id="system",
                    actor_type="system",
                    action="key_rotated",
                    billing_code=identity.billing_code,
                    target_resource=agent_id,
                    details={"old_key": identity.litellm_key_id, "new_key": new_key},
                )
            )

        return new_key

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _mark_expiring(self, agent_id: str) -> None:
        """Transition an identity to 'expiring' status."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(AgentIdentity).where(AgentIdentity.id == agent_id)
            )
            identity = result.scalar_one()
            identity.status = "expiring"
            await session.merge(identity)
            await session.commit()

    async def _mark_deprovisioned(self, agent_id: str) -> None:
        """Transition an identity to 'deprovisioned' status."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(AgentIdentity).where(AgentIdentity.id == agent_id)
            )
            identity = result.scalar_one()
            identity.status = "deprovisioned"
            await session.merge(identity)
            await session.commit()
