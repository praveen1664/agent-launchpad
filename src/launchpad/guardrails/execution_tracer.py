"""Execution tracer — trace query and tree builder over audit_log entries.

Provides queryable execution traces: retrieve full traces by trace_id,
search traces by billing_code/agent/task/time range, and reconstruct
parent-child action trees from flat audit entries.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import structlog
from sqlalchemy import func, select

from launchpad.db.models.shared import AuditLog

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = structlog.get_logger()


@dataclass
class TraceNode:
    """A single node in an execution trace tree."""

    action_id: int
    action: str
    actor_id: str
    actor_type: str
    outcome: str
    timestamp: datetime
    details: dict[str, Any] | None = None
    children: list[TraceNode] = field(default_factory=list)


@dataclass
class TraceSummary:
    """Aggregated summary of a single execution trace."""

    trace_id: str
    started_at: datetime
    ended_at: datetime
    action_count: int
    root_action: str | None = None
    root_actor: str | None = None


class ExecutionTracer:
    """Query and reconstruct execution traces from audit_log entries.

    All queries operate over the ``shared.audit_log`` table using
    SQLAlchemy async sessions.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_trace(self, trace_id: str) -> list[dict[str, Any]]:
        """Retrieve all audit entries for a given trace_id, ordered by timestamp.

        Returns:
            List of dicts (one per audit entry) with all columns.
        """
        async with self._session_factory() as session:
            stmt = (
                select(AuditLog)
                .where(AuditLog.trace_id == trace_id)
                .order_by(AuditLog.timestamp)
            )
            result = await session.execute(stmt)
            rows = result.scalars().all()

        return [
            {
                "id": row.id,
                "timestamp": row.timestamp,
                "actor_id": row.actor_id,
                "actor_type": row.actor_type,
                "billing_code": row.billing_code,
                "action": row.action,
                "target_system": row.target_system,
                "target_resource": row.target_resource,
                "details": row.details,
                "cost_usd": float(row.cost_usd) if row.cost_usd is not None else None,
                "correlation_id": row.correlation_id,
                "parent_action_id": row.parent_action_id,
                "trace_id": row.trace_id,
                "outcome": row.outcome,
            }
            for row in rows
        ]

    async def query_traces(
        self,
        *,
        billing_code: str | None = None,
        agent_id: str | None = None,
        task_id: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 50,
    ) -> list[TraceSummary]:
        """Query distinct traces with aggregation and filtering.

        Filters:
            billing_code: Match entries with this billing_code.
            agent_id: Match entries where actor_id equals this value.
            task_id: Match entries where details->>'task_id' equals this value.
            start_time: Only traces that started at or after this time.
            end_time: Only traces that ended at or before this time.
            limit: Maximum number of trace summaries to return.

        Returns:
            List of TraceSummary ordered by started_at descending.
        """
        started_at = func.min(AuditLog.timestamp).label("started_at")
        ended_at = func.max(AuditLog.timestamp).label("ended_at")
        action_count = func.count().label("action_count")

        stmt = (
            select(
                AuditLog.trace_id,
                started_at,
                ended_at,
                action_count,
            )
            .where(AuditLog.trace_id.isnot(None))
            .group_by(AuditLog.trace_id)
        )

        # Apply row-level filters (before grouping).
        if billing_code is not None:
            stmt = stmt.where(AuditLog.billing_code == billing_code)
        if agent_id is not None:
            stmt = stmt.where(AuditLog.actor_id == agent_id)
        if task_id is not None:
            stmt = stmt.where(AuditLog.details["task_id"].astext == task_id)

        # Apply aggregate filters (HAVING).
        if start_time is not None:
            stmt = stmt.having(func.min(AuditLog.timestamp) >= start_time)
        if end_time is not None:
            stmt = stmt.having(func.max(AuditLog.timestamp) <= end_time)

        stmt = stmt.order_by(started_at.desc()).limit(limit)

        async with self._session_factory() as session:
            result = await session.execute(stmt)
            rows = result.all()

        return [
            TraceSummary(
                trace_id=row.trace_id,
                started_at=row.started_at,
                ended_at=row.ended_at,
                action_count=row.action_count,
            )
            for row in rows
        ]

    def build_trace_tree(self, entries: list[dict[str, Any]]) -> list[TraceNode]:
        """Reconstruct a parent-child tree from flat audit entries.

        Pure function (no DB access). Entries with no parent_action_id
        or whose parent_action_id is not found become root nodes.

        Args:
            entries: List of dicts from get_trace().

        Returns:
            List of root TraceNode objects with children populated.
        """
        if not entries:
            return []

        # Build nodes indexed by action_id.
        nodes: dict[int, TraceNode] = {}
        for entry in entries:
            node = TraceNode(
                action_id=entry["id"],
                action=entry["action"],
                actor_id=entry["actor_id"],
                actor_type=entry["actor_type"],
                outcome=entry["outcome"],
                timestamp=entry["timestamp"],
                details=entry.get("details"),
            )
            nodes[entry["id"]] = node

        # Link children to parents.
        roots: list[TraceNode] = []
        for entry in entries:
            node = nodes[entry["id"]]
            parent_id = entry.get("parent_action_id")
            if parent_id is not None and parent_id in nodes:
                nodes[parent_id].children.append(node)
            else:
                roots.append(node)

        return roots
