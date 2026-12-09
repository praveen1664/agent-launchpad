"""Structured logging configuration for the Launchpad application.

Provides JSON-structured logging with contextvars-based correlation IDs.
Call configure_logging() once at application startup. All modules use
structlog.get_logger() or stdlib logging.getLogger() -- both produce
JSON output with context fields.
"""

import logging
import uuid

import structlog
from structlog.contextvars import bind_contextvars, clear_contextvars


def configure_logging(log_level: str = "INFO", json_output: bool = True) -> None:
    """Configure structured logging for the application.

    Sets up structlog with JSONRenderer and contextvars integration.
    Also configures stdlib logging root handler with ProcessorFormatter
    so third-party library logs (SQLAlchemy, httpx, asyncpg) are captured
    in structured format.

    Args:
        log_level: Logging level string (DEBUG, INFO, WARNING, ERROR).
        json_output: If True, output JSON. If False, use console renderer (dev mode).
    """
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    renderer = structlog.processors.JSONRenderer() if json_output else structlog.dev.ConsoleRenderer()

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
        foreign_pre_chain=shared_processors,
    )

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, log_level.upper()))


def bind_operation_context(
    request_id: str | None = None,
    agent_id: str | None = None,
    billing_code: str | None = None,
    correlation_id: str | None = None,
) -> None:
    """Bind operation context fields to the current async context.

    These fields will appear in all subsequent log lines from the
    current coroutine context until clear_operation_context() is called.

    Args:
        request_id: Unique ID for this request/operation.
        agent_id: Agent identity performing the operation.
        billing_code: Billing code for cost attribution.
        correlation_id: ID linking related operations across services.
    """
    ctx: dict[str, str] = {}
    ctx["request_id"] = request_id or str(uuid.uuid4())
    if agent_id:
        ctx["agent_id"] = agent_id
    if billing_code:
        ctx["billing_code"] = billing_code
    ctx["correlation_id"] = correlation_id or str(uuid.uuid4())
    bind_contextvars(**ctx)


def clear_operation_context() -> None:
    """Clear all bound context fields. Call at end of operation."""
    clear_contextvars()
