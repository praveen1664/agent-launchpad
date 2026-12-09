"""Tests for launchpad.guardrails.execution_tracer — trace query and tree builder."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

from launchpad.guardrails.execution_tracer import ExecutionTracer, TraceNode, TraceSummary


def _make_audit_row(
    row_id=1,
    trace_id="trace-abc",
    actor_id="agent-1",
    actor_type="agent",
    action="deploy",
    billing_code="infra_launchpad",
    outcome="success",
    parent_action_id=None,
    timestamp=None,
    details=None,
):
    """Create a mock AuditLog row."""
    row = MagicMock()
    row.id = row_id
    row.trace_id = trace_id
    row.actor_id = actor_id
    row.actor_type = actor_type
    row.action = action
    row.billing_code = billing_code
    row.outcome = outcome
    row.parent_action_id = parent_action_id
    row.timestamp = timestamp or datetime.now(UTC)
    row.details = details
    row.target_system = None
    row.target_resource = None
    row.cost_usd = None
    row.correlation_id = None
    return row


def _make_session_factory(rows=None):
    """Create a mock session factory returning given rows."""
    session = AsyncMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)

    mock_result = MagicMock()
    if rows is not None:
        mock_result.scalars.return_value.all.return_value = rows
        mock_result.all.return_value = rows
    else:
        mock_result.scalars.return_value.all.return_value = []
        mock_result.all.return_value = []

    session.execute = AsyncMock(return_value=mock_result)

    factory = MagicMock(return_value=session)
    return factory, session


class TestGetTrace:
    async def test_get_trace_returns_ordered_entries(self):
        """get_trace returns entries ordered by timestamp."""
        t1 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC)
        t2 = datetime(2026, 1, 1, 10, 1, 0, tzinfo=UTC)
        t3 = datetime(2026, 1, 1, 10, 2, 0, tzinfo=UTC)

        rows = [
            _make_audit_row(row_id=1, action="start", timestamp=t1),
            _make_audit_row(row_id=2, action="process", timestamp=t2),
            _make_audit_row(row_id=3, action="finish", timestamp=t3),
        ]
        factory, _session = _make_session_factory(rows)

        tracer = ExecutionTracer(session_factory=factory)
        entries = await tracer.get_trace("trace-abc")

        assert len(entries) == 3
        assert entries[0]["action"] == "start"
        assert entries[1]["action"] == "process"
        assert entries[2]["action"] == "finish"
        assert entries[0]["trace_id"] == "trace-abc"

    async def test_get_trace_empty(self):
        """get_trace returns empty list for unknown trace_id."""
        factory, _session = _make_session_factory([])

        tracer = ExecutionTracer(session_factory=factory)
        entries = await tracer.get_trace("nonexistent")

        assert entries == []


class TestQueryTraces:
    async def test_query_by_billing_code(self):
        """query_traces applies billing_code filter."""
        summary_row = MagicMock()
        summary_row.trace_id = "trace-1"
        summary_row.started_at = datetime(2026, 1, 1, tzinfo=UTC)
        summary_row.ended_at = datetime(2026, 1, 1, 0, 5, 0, tzinfo=UTC)
        summary_row.action_count = 3

        factory, session = _make_session_factory()
        # Override to return summary rows from .all() directly.
        mock_result = MagicMock()
        mock_result.all.return_value = [summary_row]
        session.execute = AsyncMock(return_value=mock_result)

        tracer = ExecutionTracer(session_factory=factory)
        summaries = await tracer.query_traces(billing_code="infra_launchpad")

        assert len(summaries) == 1
        assert isinstance(summaries[0], TraceSummary)
        assert summaries[0].trace_id == "trace-1"
        assert summaries[0].action_count == 3

    async def test_query_by_agent_id(self):
        """query_traces applies actor_id filter for agent_id."""
        summary_row = MagicMock()
        summary_row.trace_id = "trace-2"
        summary_row.started_at = datetime(2026, 1, 1, tzinfo=UTC)
        summary_row.ended_at = datetime(2026, 1, 1, 0, 10, 0, tzinfo=UTC)
        summary_row.action_count = 5

        factory, session = _make_session_factory()
        mock_result = MagicMock()
        mock_result.all.return_value = [summary_row]
        session.execute = AsyncMock(return_value=mock_result)

        tracer = ExecutionTracer(session_factory=factory)
        summaries = await tracer.query_traces(agent_id="agent-coder-1")

        assert len(summaries) == 1
        assert summaries[0].trace_id == "trace-2"

    async def test_query_by_time_range(self):
        """query_traces applies start_time/end_time filters."""
        factory, session = _make_session_factory()
        mock_result = MagicMock()
        mock_result.all.return_value = []
        session.execute = AsyncMock(return_value=mock_result)

        tracer = ExecutionTracer(session_factory=factory)
        now = datetime.now(UTC)
        summaries = await tracer.query_traces(
            start_time=now - timedelta(hours=1),
            end_time=now,
        )

        assert summaries == []
        # Verify execute was called (query was built and executed).
        session.execute.assert_awaited_once()

    async def test_query_returns_summaries(self):
        """query_traces returns properly typed TraceSummary objects."""
        summary_row = MagicMock()
        summary_row.trace_id = "trace-3"
        summary_row.started_at = datetime(2026, 2, 1, 12, 0, 0, tzinfo=UTC)
        summary_row.ended_at = datetime(2026, 2, 1, 12, 30, 0, tzinfo=UTC)
        summary_row.action_count = 10

        factory, session = _make_session_factory()
        mock_result = MagicMock()
        mock_result.all.return_value = [summary_row]
        session.execute = AsyncMock(return_value=mock_result)

        tracer = ExecutionTracer(session_factory=factory)
        summaries = await tracer.query_traces()

        assert len(summaries) == 1
        s = summaries[0]
        assert isinstance(s, TraceSummary)
        assert s.trace_id == "trace-3"
        assert s.started_at == datetime(2026, 2, 1, 12, 0, 0, tzinfo=UTC)
        assert s.ended_at == datetime(2026, 2, 1, 12, 30, 0, tzinfo=UTC)
        assert s.action_count == 10


class TestBuildTraceTree:
    def test_flat_entries_become_tree(self):
        """3 entries (root -> child -> grandchild) form a tree."""
        t = datetime(2026, 1, 1, tzinfo=UTC)
        entries = [
            {
                "id": 1,
                "action": "root_op",
                "actor_id": "agent-1",
                "actor_type": "agent",
                "outcome": "success",
                "timestamp": t,
                "details": None,
                "parent_action_id": None,
            },
            {
                "id": 2,
                "action": "child_op",
                "actor_id": "agent-1",
                "actor_type": "agent",
                "outcome": "success",
                "timestamp": t,
                "details": None,
                "parent_action_id": 1,
            },
            {
                "id": 3,
                "action": "grandchild_op",
                "actor_id": "agent-1",
                "actor_type": "agent",
                "outcome": "success",
                "timestamp": t,
                "details": None,
                "parent_action_id": 2,
            },
        ]

        tracer = ExecutionTracer(session_factory=MagicMock())
        roots = tracer.build_trace_tree(entries)

        assert len(roots) == 1
        assert roots[0].action == "root_op"
        assert len(roots[0].children) == 1
        assert roots[0].children[0].action == "child_op"
        assert len(roots[0].children[0].children) == 1
        assert roots[0].children[0].children[0].action == "grandchild_op"

    def test_multiple_roots(self):
        """2 entries with no parent both become roots."""
        t = datetime(2026, 1, 1, tzinfo=UTC)
        entries = [
            {
                "id": 1,
                "action": "root_a",
                "actor_id": "agent-1",
                "actor_type": "agent",
                "outcome": "success",
                "timestamp": t,
                "details": None,
                "parent_action_id": None,
            },
            {
                "id": 2,
                "action": "root_b",
                "actor_id": "agent-2",
                "actor_type": "agent",
                "outcome": "success",
                "timestamp": t,
                "details": None,
                "parent_action_id": None,
            },
        ]

        tracer = ExecutionTracer(session_factory=MagicMock())
        roots = tracer.build_trace_tree(entries)

        assert len(roots) == 2
        assert {r.action for r in roots} == {"root_a", "root_b"}

    def test_empty_entries(self):
        """Empty list returns empty list."""
        tracer = ExecutionTracer(session_factory=MagicMock())
        roots = tracer.build_trace_tree([])
        assert roots == []

    def test_orphan_entries_become_roots(self):
        """Entry with parent_action_id not in list is treated as root."""
        t = datetime(2026, 1, 1, tzinfo=UTC)
        entries = [
            {
                "id": 10,
                "action": "orphan_op",
                "actor_id": "agent-1",
                "actor_type": "agent",
                "outcome": "success",
                "timestamp": t,
                "details": None,
                "parent_action_id": 999,  # Not in entries.
            },
        ]

        tracer = ExecutionTracer(session_factory=MagicMock())
        roots = tracer.build_trace_tree(entries)

        assert len(roots) == 1
        assert roots[0].action == "orphan_op"
        assert isinstance(roots[0], TraceNode)
