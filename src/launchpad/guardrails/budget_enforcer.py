"""Budget enforcement with burn-rate circuit breaker.

Monitors agent spend velocity via windowed queries against
financial.cost_entries and blocks keys through KeyProvider when
burn rate exceeds configurable thresholds.  LiteLLM natively
enforces max_budget (HTTP 400 BudgetExceededError); this module
adds the *circuit breaker* layer that detects anomalous velocity.

All key/budget operations delegate to KeyProvider -- no direct
httpx/LiteLLM calls in this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import structlog
from sqlalchemy import func, select

from launchpad.db.models.financial import CostEntry

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from launchpad.guardrails.audit_logger import AuditLogger
    from launchpad.guardrails.protocols import KeyProvider

logger = structlog.get_logger()


@dataclass
class BurnRateThreshold:
    """Circuit breaker threshold definition.

    Parameters
    ----------
    max_pct:
        Percentage of daily budget (e.g., 50.0 = 50%).
    window_minutes:
        Time window to measure spend in.
    action:
        What to do when threshold is exceeded -- ``"pause"`` blocks
        the key, ``"alert"`` logs a warning without blocking.
    """

    max_pct: float
    window_minutes: int
    action: str  # "pause" or "alert"


_DEFAULT_THRESHOLDS: list[BurnRateThreshold] = [
    BurnRateThreshold(max_pct=50.0, window_minutes=10, action="pause"),
    BurnRateThreshold(max_pct=80.0, window_minutes=30, action="alert"),
]


class BudgetEnforcer:
    """Burn-rate circuit breaker for agent spend velocity.

    Periodically checks agent spend in configurable windows against
    their daily budget.  When burn rate exceeds a threshold the
    circuit breaker either blocks the key (``pause``) or emits an
    alert.

    Parameters
    ----------
    key_provider:
        KeyProvider protocol instance (e.g., LiteLLMKeyProvider).
    session_factory:
        Async session factory for database queries.
    thresholds:
        Ordered list of ``BurnRateThreshold``.  Checked ascending by
        ``max_pct``.  Defaults to 50%/10min=pause, 80%/30min=alert.
    poll_interval_seconds:
        How often the circuit breaker polls (informational; the caller
        controls the polling loop).
    audit_logger:
        Optional ``AuditLogger`` from 03-01 -- if provided, circuit
        breaker actions are logged as audit events.
    """

    def __init__(
        self,
        key_provider: KeyProvider,
        session_factory: async_sessionmaker[AsyncSession],
        thresholds: list[BurnRateThreshold] | None = None,
        poll_interval_seconds: int = 60,
        audit_logger: AuditLogger | None = None,
    ) -> None:
        self._key_provider = key_provider
        self._session_factory = session_factory
        self._thresholds = sorted(
            thresholds or _DEFAULT_THRESHOLDS,
            key=lambda t: t.max_pct,
        )
        self.poll_interval_seconds = poll_interval_seconds
        self._audit_logger = audit_logger

    async def check_agent_burn_rate(
        self, agent_id: str, key_id: str
    ) -> str | None:
        """Check spend velocity against all thresholds.

        Returns the action string of the first triggered threshold
        (sorted ascending by ``max_pct``), or ``None`` if all pass.
        """
        now = datetime.now(UTC)

        for threshold in self._thresholds:
            window_start = now - timedelta(minutes=threshold.window_minutes)
            spend = await self._get_spend_in_window(agent_id, window_start, now)

            daily_budget = await self._get_daily_budget(agent_id)
            if daily_budget <= 0.0:
                # No budget configured -- safe to skip.
                return None

            burn_pct = (spend / daily_budget) * 100

            if burn_pct >= threshold.max_pct:
                logger.warning(
                    "burn_rate_threshold_exceeded",
                    agent_id=agent_id,
                    key_id=key_id,
                    burn_pct=round(burn_pct, 2),
                    threshold_pct=threshold.max_pct,
                    window_minutes=threshold.window_minutes,
                    action=threshold.action,
                )
                if threshold.action == "pause":
                    reason = (
                        f"Circuit breaker: {burn_pct:.1f}% of daily budget "
                        f"spent in {threshold.window_minutes}min "
                        f"(threshold: {threshold.max_pct}%)"
                    )
                    await self._block_key(key_id, reason)
                    await self._log_audit_event(agent_id, key_id, reason)
                return threshold.action

        return None

    async def _get_spend_in_window(
        self,
        agent_id: str,
        window_start: datetime,
        window_end: datetime,
    ) -> float:
        """Sum spend from financial.cost_entries for agent in window."""
        stmt = select(
            func.coalesce(func.sum(CostEntry.amount_usd), 0)
        ).where(
            CostEntry.agent_identity_id == agent_id,
            CostEntry.timestamp >= window_start,
            CostEntry.timestamp <= window_end,
        )
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            total = result.scalar_one()
        return float(total)

    async def _get_daily_budget(self, agent_id: str) -> float:
        """Resolve daily budget for an agent.

        Strategy:
        1. Query ``shared.budgets`` for budget_type='daily' matching
           the agent's billing_code.
        2. Fallback: query ``shared.agent_identities`` for
           ``budget_monthly_usd`` and divide by 30.
        3. Return 0.0 if nothing found (caller skips check).
        """
        from launchpad.db.models.shared import AgentIdentity, Budget

        async with self._session_factory() as session:
            # Step 1: Look for an explicit daily budget via billing_code.
            identity_stmt = select(AgentIdentity).where(
                AgentIdentity.id == agent_id,
            )
            identity_result = await session.execute(identity_stmt)
            identity = identity_result.scalar_one_or_none()

            if identity is None:
                return 0.0

            budget_stmt = select(Budget.amount_usd).where(
                Budget.billing_code == identity.billing_code,
                Budget.budget_type == "daily",
            )
            budget_result = await session.execute(budget_stmt)
            daily_amount = budget_result.scalar_one_or_none()

            if daily_amount is not None:
                return float(daily_amount)

            # Step 2: Derive from monthly.
            if identity.budget_monthly_usd:
                return float(identity.budget_monthly_usd) / 30

        return 0.0

    async def _block_key(self, key_id: str, reason: str) -> None:
        """Block a key via KeyProvider."""
        await self._key_provider.block_key(key_id, reason)
        logger.info("key_blocked_circuit_breaker", key_id=key_id, reason=reason)

    async def _unblock_key(self, key_id: str) -> None:
        """Unblock a key via KeyProvider (manual recovery)."""
        await self._key_provider.unblock_key(key_id)
        logger.info("key_unblocked_circuit_breaker", key_id=key_id)

    async def _log_audit_event(
        self, agent_id: str, key_id: str, reason: str
    ) -> None:
        """Log circuit breaker action as audit event (if logger configured)."""
        if self._audit_logger is None:
            return

        from launchpad.guardrails.audit_logger import AuditEvent

        event = AuditEvent(
            actor_id="system:circuit_breaker",
            actor_type="system",
            action="circuit_breaker:block_key",
            target_system="litellm",
            target_resource=key_id,
            details={"agent_id": agent_id, "reason": reason},
        )
        await self._audit_logger.log(event)


async def sync_budget(
    key_provider: KeyProvider,
    key_id: str,
    max_budget: float,
    budget_duration: str = "30d",
) -> None:
    """Set the hard budget limit on a key via KeyProvider.

    Called during provisioning to sync the max_budget as a hard limit.
    Retry logic lives inside the KeyProvider implementation.

    Parameters
    ----------
    key_provider:
        KeyProvider protocol instance.
    key_id:
        The key to set the budget on.
    max_budget:
        Maximum spend in USD.
    budget_duration:
        Duration string (e.g., ``"30d"``).
    """
    await key_provider.set_budget_limit(key_id, max_budget, budget_duration)
    logger.info(
        "budget_synced",
        key_id=key_id,
        max_budget=max_budget,
        budget_duration=budget_duration,
    )
