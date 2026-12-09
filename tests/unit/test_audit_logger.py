"""Tests for launchpad.guardrails.audit_logger — audit events and traced_action."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from launchpad.guardrails.audit_logger import (
    AuditEvent,
    AuditLogger,
    _current_action_id,
    _current_trace_id,
    traced_action,
)


@pytest.fixture(autouse=True)
def _reset_contextvars():
    """Reset contextvars before and after each test."""
    t1 = _current_action_id.set(None)
    t2 = _current_trace_id.set(None)
    yield
    _current_action_id.reset(t1)
    _current_trace_id.reset(t2)


def _make_session_factory():
    """Create a mock async session factory matching async_sessionmaker pattern.

    async_sessionmaker() returns an AsyncSession which is an async context manager.
    """
    session = AsyncMock()
    row_id_counter = iter(range(1, 100))

    async def fake_refresh(row):
        row.id = next(row_id_counter)

    session.refresh.side_effect = fake_refresh
    session.commit = AsyncMock()
    session.add = MagicMock()

    # The factory() call returns a context manager that yields session.
    ctx = AsyncMock()
    ctx.__aenter__ = AsyncMock(return_value=session)
    ctx.__aexit__ = AsyncMock(return_value=False)

    factory = MagicMock()
    factory.return_value = ctx
    return factory, session


class TestAuditLogger:
    async def test_log_writes_event(self):
        factory, session = _make_session_factory()
        logger = AuditLogger(session_factory=factory)

        event = AuditEvent(
            actor_id="agent-1",
            actor_type="agent",
            action="provision_key",
            billing_code="fintech_gw",
        )
        row_id = await logger.log(event)

        assert row_id is not None
        session.add.assert_called_once()
        session.commit.assert_awaited_once()

    async def test_log_auto_fills_from_contextvars(self):
        factory, _session = _make_session_factory()
        logger = AuditLogger(session_factory=factory)

        _current_trace_id.set("trace-abc")
        _current_action_id.set(42)

        event = AuditEvent(
            actor_id="agent-2",
            actor_type="agent",
            action="rotate_key",
        )
        await logger.log(event)

        assert event.trace_id == "trace-abc"
        assert event.parent_action_id == 42

    async def test_log_swallows_db_errors(self):
        factory = AsyncMock()
        factory.return_value.__aenter__ = AsyncMock(
            side_effect=RuntimeError("DB down")
        )
        factory.return_value.__aexit__ = AsyncMock(return_value=False)
        logger = AuditLogger(session_factory=factory)

        event = AuditEvent(
            actor_id="agent-3",
            actor_type="agent",
            action="block_key",
        )
        result = await logger.log(event)
        assert result is None  # no exception raised

    async def test_log_preserves_explicit_trace_id(self):
        """Explicit trace_id on event is not overwritten by contextvar."""
        factory, _session = _make_session_factory()
        logger = AuditLogger(session_factory=factory)

        _current_trace_id.set("contextvar-trace")

        event = AuditEvent(
            actor_id="agent-4",
            actor_type="agent",
            action="test",
            trace_id="explicit-trace",
        )
        await logger.log(event)

        assert event.trace_id == "explicit-trace"


class TestTracedAction:
    async def test_traced_action_success(self):
        factory, session = _make_session_factory()
        logger = AuditLogger(session_factory=factory)

        async with traced_action(
            logger,
            actor_id="agent-1",
            actor_type="agent",
            action="deploy",
        ) as action_id:
            assert action_id is not None

        # One log call: the initial success event.
        assert session.add.call_count == 1

    async def test_traced_action_error(self):
        factory, session = _make_session_factory()
        logger = AuditLogger(session_factory=factory)

        with pytest.raises(ValueError, match="boom"):
            async with traced_action(
                logger,
                actor_id="agent-1",
                actor_type="agent",
                action="deploy",
            ):
                raise ValueError("boom")

        # Two log calls: initial success + error follow-up.
        assert session.add.call_count == 2

    async def test_traced_action_nesting(self):
        factory, session = _make_session_factory()
        logger = AuditLogger(session_factory=factory)

        async with traced_action(  # noqa: SIM117
            logger,
            actor_id="agent-outer",
            actor_type="agent",
            action="outer",
        ):
            # Inner action should see outer's row_id as parent.
            async with traced_action(
                logger,
                actor_id="agent-inner",
                actor_type="agent",
                action="inner",
            ):
                pass

        # Both outer and inner wrote events.
        assert session.add.call_count == 2

        # Check that the inner event has the outer's row id as parent.
        # The first add call is the outer event (row_id=1),
        # the second is the inner event which should have parent_action_id=1.
        inner_row = session.add.call_args_list[1][0][0]
        assert inner_row.parent_action_id == 1

    async def test_traced_action_creates_trace_id(self):
        factory, _session = _make_session_factory()
        logger = AuditLogger(session_factory=factory)

        assert _current_trace_id.get() is None

        async with traced_action(
            logger,
            actor_id="agent-1",
            actor_type="agent",
            action="test",
        ):
            # Inside the context, trace_id should be set.
            assert _current_trace_id.get() is not None

        # After exit, trace_id should be reset.
        assert _current_trace_id.get() is None

    async def test_traced_action_shares_trace_id_across_nesting(self):
        factory, _ = _make_session_factory()
        logger = AuditLogger(session_factory=factory)

        captured_trace_ids: list[str | None] = []

        async with traced_action(
            logger,
            actor_id="outer",
            actor_type="agent",
            action="outer",
        ):
            captured_trace_ids.append(_current_trace_id.get())
            async with traced_action(
                logger,
                actor_id="inner",
                actor_type="agent",
                action="inner",
            ):
                captured_trace_ids.append(_current_trace_id.get())

        # Both should share the same trace_id.
        assert captured_trace_ids[0] is not None
        assert captured_trace_ids[0] == captured_trace_ids[1]

    async def test_traced_action_resets_context_on_error(self):
        factory, _ = _make_session_factory()
        logger = AuditLogger(session_factory=factory)

        assert _current_action_id.get() is None

        with pytest.raises(RuntimeError):
            async with traced_action(
                logger,
                actor_id="agent-1",
                actor_type="agent",
                action="fail",
            ):
                raise RuntimeError("crash")

        # Context should be reset after error.
        assert _current_action_id.get() is None
        assert _current_trace_id.get() is None
