"""Tests for structured logging configuration and context binding."""

from __future__ import annotations

import io
import json
import logging
import re

import pytest
import structlog

from launchpad.logging import (
    bind_operation_context,
    clear_operation_context,
    configure_logging,
)


@pytest.fixture(autouse=True)
def _reset_logging():
    """Reset logging state before and after each test."""
    clear_operation_context()
    yield
    clear_operation_context()
    # Reset structlog configuration to avoid cache pollution
    structlog.reset_defaults()
    # Remove all handlers from root logger
    root = logging.getLogger()
    root.handlers.clear()


def _capture_log_output(log_level: str = "DEBUG", json_output: bool = True) -> io.StringIO:
    """Configure logging and attach a StringIO handler for capturing output.

    Returns the StringIO buffer. Caller should log a message, then read
    ``buffer.getvalue()`` to get the captured output.
    """
    configure_logging(log_level=log_level, json_output=json_output)
    buffer = io.StringIO()
    # Replace the StreamHandler's stream with our buffer
    root = logging.getLogger()
    for handler in root.handlers:
        if isinstance(handler, logging.StreamHandler):
            handler.stream = buffer
    return buffer


class TestConfigureLogging:
    """Tests for configure_logging()."""

    def test_configure_logging_sets_root_handler(self):
        configure_logging()
        root = logging.getLogger()
        assert len(root.handlers) == 1
        handler = root.handlers[0]
        assert isinstance(handler, logging.StreamHandler)
        assert isinstance(handler.formatter, structlog.stdlib.ProcessorFormatter)

    def test_log_output_is_json(self):
        buffer = _capture_log_output(json_output=True)
        logger = structlog.get_logger()
        logger.info("test_event")
        output = buffer.getvalue().strip()
        # Should be valid JSON
        parsed = json.loads(output)
        assert parsed["event"] == "test_event"

    def test_log_includes_log_level(self):
        buffer = _capture_log_output(json_output=True)
        logger = structlog.get_logger()
        logger.info("level_check")
        output = buffer.getvalue().strip()
        parsed = json.loads(output)
        assert "level" in parsed
        assert parsed["level"] == "info"

    def test_log_includes_timestamp(self):
        buffer = _capture_log_output(json_output=True)
        logger = structlog.get_logger()
        logger.info("timestamp_check")
        output = buffer.getvalue().strip()
        parsed = json.loads(output)
        assert "timestamp" in parsed

    def test_console_renderer_mode(self):
        buffer = _capture_log_output(json_output=False)
        logger = structlog.get_logger()
        logger.info("console_event")
        output = buffer.getvalue().strip()
        # Console output should NOT be valid JSON
        with pytest.raises(json.JSONDecodeError):
            json.loads(output)
        # But should contain the event text
        assert "console_event" in output


class TestBindOperationContext:
    """Tests for bind_operation_context() and clear_operation_context()."""

    def test_bind_operation_context_adds_fields(self):
        buffer = _capture_log_output(json_output=True)
        bind_operation_context(request_id="req-1", billing_code="test_proj")
        logger = structlog.get_logger()
        logger.info("context_test")
        output = buffer.getvalue().strip()
        parsed = json.loads(output)
        assert parsed["request_id"] == "req-1"
        assert parsed["billing_code"] == "test_proj"

    def test_clear_operation_context_removes_fields(self):
        buffer = _capture_log_output(json_output=True)
        bind_operation_context(request_id="req-2", agent_id="agent-x")
        clear_operation_context()
        logger = structlog.get_logger()
        logger.info("cleared_test")
        output = buffer.getvalue().strip()
        parsed = json.loads(output)
        assert "request_id" not in parsed
        assert "agent_id" not in parsed

    def test_bind_generates_uuid_for_request_id(self):
        buffer = _capture_log_output(json_output=True)
        bind_operation_context()  # No request_id supplied
        logger = structlog.get_logger()
        logger.info("uuid_check")
        output = buffer.getvalue().strip()
        parsed = json.loads(output)
        assert "request_id" in parsed
        # Verify it looks like a UUID (8-4-4-4-12 hex pattern)
        uuid_pattern = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
        assert uuid_pattern.match(parsed["request_id"])

    def test_bind_generates_uuid_for_correlation_id(self):
        buffer = _capture_log_output(json_output=True)
        bind_operation_context()  # No correlation_id supplied
        logger = structlog.get_logger()
        logger.info("corr_check")
        output = buffer.getvalue().strip()
        parsed = json.loads(output)
        assert "correlation_id" in parsed
        uuid_pattern = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
        assert uuid_pattern.match(parsed["correlation_id"])

    def test_bind_with_all_fields(self):
        buffer = _capture_log_output(json_output=True)
        bind_operation_context(
            request_id="req-all",
            agent_id="agent-1",
            billing_code="proj_alpha",
            correlation_id="corr-all",
        )
        logger = structlog.get_logger()
        logger.info("all_fields")
        output = buffer.getvalue().strip()
        parsed = json.loads(output)
        assert parsed["request_id"] == "req-all"
        assert parsed["agent_id"] == "agent-1"
        assert parsed["billing_code"] == "proj_alpha"
        assert parsed["correlation_id"] == "corr-all"


class TestStdlibIntegration:
    """Tests for stdlib logging integration."""

    def test_stdlib_logs_are_captured(self):
        buffer = _capture_log_output(json_output=True)
        stdlib_logger = logging.getLogger("some_library")
        stdlib_logger.info("lib event")
        output = buffer.getvalue().strip()
        # Should be valid JSON (proves foreign_pre_chain works)
        parsed = json.loads(output)
        assert parsed["event"] == "lib event"
        assert "timestamp" in parsed
        assert "level" in parsed
