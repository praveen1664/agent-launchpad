"""Audit logging service with traced_action context manager.

Writes structured audit events to shared.audit_log. Nested async
operations are linked via contextvars (parent_action_id, trace_id).
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import structlog

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchpad.db.models.shared import AuditLog

logger = structlog.get_logger()

# Context propagation for parent-child action linking.
_current_action_id: ContextVar[int | None] = ContextVar("_current_action_id", default=None)
_current_trace_id: ContextVar[str | None] = ContextVar("_current_trace_id", default=None)


@dataclass
class AuditEvent:
    """Structured audit event for logging."""

    actor_id: str
    actor_type: str  # "agent", "human", "system"
    action: str
    action_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    trace_id: str | None = None
    parent_action_id: int | None = None
    billing_code: str | None = None
    target_system: str | None = None
    target_resource: str | None = None
    outcome: str = "success"
    correlation_id: str | None = None
    details: dict[str, Any] | None = None
    cost_usd: float | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


class AuditLogger:
    """Writes audit events to shared.audit_log."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def log(self, event: AuditEvent) -> int | None:
        """Persist an audit event. Returns the DB row id, or None on failure.

        Auto-fills trace_id and parent_action_id from contextvars if not set.
        Best-effort: DB errors are logged but not propagated.
        """
        if event.trace_id is None:
            event.trace_id = _current_trace_id.get()
        if event.parent_action_id is None:
            event.parent_action_id = _current_action_id.get()

        try:
            async with self._session_factory() as session:
                row = AuditLog(
                    timestamp=event.timestamp,
                    actor_id=event.actor_id,
                    actor_type=event.actor_type,
                    billing_code=event.billing_code,
                    action=event.action,
                    target_system=event.target_system,
                    target_resource=event.target_resource,
                    details=event.details,
                    cost_usd=event.cost_usd,
                    correlation_id=event.correlation_id,
                    parent_action_id=event.parent_action_id,
                    trace_id=event.trace_id,
                    outcome=event.outcome,
                )
                session.add(row)
                await session.commit()
                await session.refresh(row)
                logger.debug(
                    "audit_event_logged",
                    action=event.action,
                    actor_id=event.actor_id,
                    row_id=row.id,
                )
                return row.id
        except Exception:
            logger.warning(
                "audit_event_write_failed",
                action=event.action,
                actor_id=event.actor_id,
                exc_info=True,
            )
            return None

    async def query_by_trace(self, trace_id: str) -> list[AuditEvent]:
        """Return all audit events for a trace_id, ordered by timestamp."""
        from sqlalchemy import select

        async with self._session_factory() as session:
            stmt = (
                select(AuditLog)
                .where(AuditLog.trace_id == trace_id)
                .order_by(AuditLog.timestamp)
            )
            result = await session.execute(stmt)
            rows = result.scalars().all()

        return [
            AuditEvent(
                action_id=str(row.id),
                actor_id=row.actor_id,
                actor_type=row.actor_type,
                action=row.action,
                trace_id=row.trace_id,
                parent_action_id=row.parent_action_id,
                billing_code=row.billing_code,
                target_system=row.target_system,
                target_resource=row.target_resource,
                outcome=row.outcome or "success",
                correlation_id=row.correlation_id,
                details=row.details,
                cost_usd=float(row.cost_usd) if row.cost_usd is not None else None,
                timestamp=row.timestamp,
            )
            for row in rows
        ]


@asynccontextmanager
async def traced_action(
    audit_logger: AuditLogger,
    *,
    actor_id: str,
    actor_type: str,
    action: str,
    billing_code: str | None = None,
    target_system: str | None = None,
    target_resource: str | None = None,
    details: dict[str, Any] | None = None,
) -> AsyncGenerator[str]:
    """Context manager that creates a traced audit event.

    Yields the action_id (UUID). On success keeps outcome="success";
    on exception updates outcome="error", adds error to details, and re-raises.

    The event is written to DB *before* yield so that nested traced_actions
    can reference this action's row id as their parent_action_id.
    On error, a second log call records the failure outcome.
    """
    action_id = str(uuid.uuid4())

    # Capture current trace context.
    parent_action_id = _current_action_id.get()
    trace_id = _current_trace_id.get() or str(uuid.uuid4())

    event = AuditEvent(
        action_id=action_id,
        actor_id=actor_id,
        actor_type=actor_type,
        action=action,
        trace_id=trace_id,
        parent_action_id=parent_action_id,
        billing_code=billing_code,
        target_system=target_system,
        target_resource=target_resource,
        details=dict(details) if details else {},
        outcome="success",
    )

    # Write event before yield so nested actions can reference our row id.
    row_id = await audit_logger.log(event)

    # Set contextvars so nested traced_actions see us as parent.
    action_id_token = _current_action_id.set(row_id)
    trace_id_token = _current_trace_id.set(trace_id)

    try:
        yield action_id
    except Exception as exc:
        # Log the error outcome as a follow-up event.
        error_details = dict(event.details) if event.details else {}
        error_details["error"] = str(exc)
        error_event = AuditEvent(
            action_id=action_id,
            actor_id=actor_id,
            actor_type=actor_type,
            action=f"{action}:error",
            trace_id=trace_id,
            parent_action_id=parent_action_id,
            billing_code=billing_code,
            target_system=target_system,
            target_resource=target_resource,
            details=error_details,
            outcome="error",
        )
        await audit_logger.log(error_event)
        raise
    finally:
        _current_action_id.reset(action_id_token)
        _current_trace_id.reset(trace_id_token)
