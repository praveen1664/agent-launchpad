"""Tests for launchpad.guardrails.budget_enforcer — burn-rate circuit breaker."""

from unittest.mock import AsyncMock, MagicMock

from launchpad.guardrails.budget_enforcer import (
    BudgetEnforcer,
    BurnRateThreshold,
    sync_budget,
)


def _make_key_provider():
    """Create a mock KeyProvider with async methods."""
    provider = AsyncMock()
    provider.block_key = AsyncMock()
    provider.unblock_key = AsyncMock()
    provider.set_budget_limit = AsyncMock()
    return provider


def _make_session_factory(*, spend_amount: float = 0.0, daily_budget_amount=None, monthly_budget: float = 300.0):
    """Create a mock session factory that returns controllable query results.

    Parameters
    ----------
    spend_amount:
        The amount returned by the SUM(cost_entries.amount_usd) query.
    daily_budget_amount:
        If set, the explicit daily budget from shared.budgets.
        If None, falls back to monthly_budget / 30.
    monthly_budget:
        The monthly budget on the agent identity (used as fallback).
    """
    session = AsyncMock()

    # Track execute calls to return different results based on the query.
    call_count = {"value": 0}

    async def fake_execute(stmt):
        call_count["value"] += 1
        result = MagicMock()

        # The queries in BudgetEnforcer are called in this order:
        # 1. _get_spend_in_window: SELECT COALESCE(SUM(amount_usd), 0) FROM cost_entries
        # 2. _get_daily_budget:
        #    a. SELECT agent_identities WHERE id = agent_id
        #    b. SELECT budgets.amount_usd WHERE billing_code AND budget_type='daily'
        #    c. (fallback to identity.budget_monthly_usd)
        #
        # We use the statement's string representation to distinguish queries.
        stmt_str = str(stmt)

        if "cost_entries" in stmt_str:
            # Spend query
            result.scalar_one.return_value = spend_amount
        elif "agent_identities" in stmt_str:
            # Agent identity query
            identity = MagicMock()
            identity.billing_code = "test_project"
            identity.budget_monthly_usd = monthly_budget
            result.scalar_one_or_none.return_value = identity
        elif "budgets" in stmt_str:
            # Daily budget query
            result.scalar_one_or_none.return_value = daily_budget_amount
        else:
            result.scalar_one.return_value = 0
            result.scalar_one_or_none.return_value = None

        return result

    session.execute = AsyncMock(side_effect=fake_execute)

    # Build context manager
    ctx = AsyncMock()
    ctx.__aenter__ = AsyncMock(return_value=session)
    ctx.__aexit__ = AsyncMock(return_value=False)

    factory = MagicMock()
    factory.return_value = ctx
    return factory, session


def _make_session_factory_no_identity():
    """Create a mock session factory where agent identity is not found."""
    session = AsyncMock()

    async def fake_execute(stmt):
        result = MagicMock()
        stmt_str = str(stmt)

        if "cost_entries" in stmt_str:
            result.scalar_one.return_value = 0.0
        elif "agent_identities" in stmt_str:
            result.scalar_one_or_none.return_value = None
        else:
            result.scalar_one_or_none.return_value = None

        return result

    session.execute = AsyncMock(side_effect=fake_execute)

    ctx = AsyncMock()
    ctx.__aenter__ = AsyncMock(return_value=session)
    ctx.__aexit__ = AsyncMock(return_value=False)

    factory = MagicMock()
    factory.return_value = ctx
    return factory, session


class TestBudgetEnforcer:
    """Tests for BudgetEnforcer circuit breaker."""

    async def test_check_burn_rate_within_limits(self):
        """Spend below all thresholds returns None."""
        provider = _make_key_provider()
        # Monthly budget = 300, daily = 10.  Spend = 1.0 -> 10% burn -> below 50%
        factory, _ = _make_session_factory(spend_amount=1.0, monthly_budget=300.0)

        enforcer = BudgetEnforcer(key_provider=provider, session_factory=factory)
        result = await enforcer.check_agent_burn_rate("agent-1", "key-1")

        assert result is None
        provider.block_key.assert_not_awaited()

    async def test_check_burn_rate_triggers_pause(self):
        """Spend at 60% in 10 minutes triggers pause and blocks key."""
        provider = _make_key_provider()
        # Monthly=300 -> daily=10.  Spend=6.0 -> 60% burn in 10min -> above 50% threshold
        factory, _ = _make_session_factory(spend_amount=6.0, monthly_budget=300.0)

        enforcer = BudgetEnforcer(key_provider=provider, session_factory=factory)
        result = await enforcer.check_agent_burn_rate("agent-1", "key-1")

        assert result == "pause"
        provider.block_key.assert_awaited_once()
        # Verify the key_id was passed correctly
        call_args = provider.block_key.call_args
        assert call_args[0][0] == "key-1"

    async def test_check_burn_rate_triggers_alert(self):
        """Spend at 85% in 30min window triggers alert without blocking.

        Uses custom thresholds where only the 80%/30min alert threshold
        is present (no pause threshold) to isolate alert behavior.
        """
        provider = _make_key_provider()
        # Daily = 10.  Spend = 8.5 -> 85% burn
        factory, _ = _make_session_factory(spend_amount=8.5, monthly_budget=300.0)

        # Only an alert threshold — no pause threshold.
        thresholds = [BurnRateThreshold(max_pct=80.0, window_minutes=30, action="alert")]
        enforcer = BudgetEnforcer(
            key_provider=provider,
            session_factory=factory,
            thresholds=thresholds,
        )
        result = await enforcer.check_agent_burn_rate("agent-1", "key-1")

        assert result == "alert"
        # Alert does NOT block the key.
        provider.block_key.assert_not_awaited()

    async def test_check_burn_rate_zero_budget(self):
        """Agent with no budget (0.0) returns None without ZeroDivisionError."""
        provider = _make_key_provider()
        factory, _ = _make_session_factory_no_identity()

        enforcer = BudgetEnforcer(key_provider=provider, session_factory=factory)
        result = await enforcer.check_agent_burn_rate("agent-unknown", "key-1")

        assert result is None
        provider.block_key.assert_not_awaited()

    async def test_block_key_calls_provider(self):
        """_block_key delegates to key_provider.block_key."""
        provider = _make_key_provider()
        factory, _ = _make_session_factory()

        enforcer = BudgetEnforcer(key_provider=provider, session_factory=factory)
        await enforcer._block_key("key-42", "test reason")

        provider.block_key.assert_awaited_once_with("key-42", "test reason")

    async def test_unblock_key_calls_provider(self):
        """_unblock_key delegates to key_provider.unblock_key."""
        provider = _make_key_provider()
        factory, _ = _make_session_factory()

        enforcer = BudgetEnforcer(key_provider=provider, session_factory=factory)
        await enforcer._unblock_key("key-42")

        provider.unblock_key.assert_awaited_once_with("key-42")

    async def test_custom_thresholds(self):
        """Custom thresholds override defaults."""
        provider = _make_key_provider()
        factory, _ = _make_session_factory(spend_amount=3.0, monthly_budget=300.0)

        # Custom: 25% in 5 min = pause
        thresholds = [BurnRateThreshold(max_pct=25.0, window_minutes=5, action="pause")]
        enforcer = BudgetEnforcer(
            key_provider=provider,
            session_factory=factory,
            thresholds=thresholds,
        )
        # 3.0 / 10.0 = 30% -> above 25% threshold
        result = await enforcer.check_agent_burn_rate("agent-1", "key-1")

        assert result == "pause"
        provider.block_key.assert_awaited_once()

    async def test_explicit_daily_budget_used(self):
        """When shared.budgets has an explicit daily budget, it is used."""
        provider = _make_key_provider()
        # Explicit daily budget of 20 USD. Spend = 5.0 -> 25% -> below 50% threshold
        factory, _ = _make_session_factory(
            spend_amount=5.0, daily_budget_amount=20.0, monthly_budget=300.0
        )

        enforcer = BudgetEnforcer(key_provider=provider, session_factory=factory)
        result = await enforcer.check_agent_burn_rate("agent-1", "key-1")

        assert result is None  # 25% < 50% threshold

    async def test_audit_logger_called_on_pause(self):
        """If audit_logger is provided, circuit breaker logs audit events."""
        provider = _make_key_provider()
        factory, _ = _make_session_factory(spend_amount=6.0, monthly_budget=300.0)
        audit_logger = AsyncMock()
        audit_logger.log = AsyncMock(return_value=1)

        enforcer = BudgetEnforcer(
            key_provider=provider,
            session_factory=factory,
            audit_logger=audit_logger,
        )
        result = await enforcer.check_agent_burn_rate("agent-1", "key-1")

        assert result == "pause"
        audit_logger.log.assert_awaited_once()
        event = audit_logger.log.call_args[0][0]
        assert event.action == "circuit_breaker:block_key"
        assert event.actor_type == "system"


class TestSyncBudget:
    """Tests for sync_budget module-level function."""

    async def test_sync_budget_delegates_to_provider(self):
        """Verify key_provider.set_budget_limit called with correct args."""
        provider = _make_key_provider()

        await sync_budget(provider, "key-99", max_budget=150.0, budget_duration="30d")

        provider.set_budget_limit.assert_awaited_once_with("key-99", 150.0, "30d")

    async def test_sync_budget_default_duration(self):
        """Default budget_duration is '30d'."""
        provider = _make_key_provider()

        await sync_budget(provider, "key-99", max_budget=100.0)

        provider.set_budget_limit.assert_awaited_once_with("key-99", 100.0, "30d")
