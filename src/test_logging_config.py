"""Tests for structured JSON logging."""

from __future__ import annotations

import io
import json
import logging

from src.logging_config import _JsonFormatter, setup_logging, log_tool_call


def _capture_logger() -> tuple[logging.Logger, io.StringIO]:
    """Return a fresh logger that writes JSON to an in-memory buffer."""
    logger = logging.getLogger("mcp")
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(_JsonFormatter())
    # Temporarily replace handlers so we capture output deterministically.
    old_handlers = logger.handlers[:]
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    return logger, buf


def _restore_handlers(logger: logging.Logger, old: list[logging.Handler] | None = None) -> None:
    if old is not None:
        logger.handlers = old


def test_setup_logging_returns_logger():
    logger = setup_logging()
    assert logger.name == "mcp"
    assert logger.level == logging.INFO


def test_json_formatter_outputs_valid_json():
    logger, buf = _capture_logger()
    logger.info("hello world")
    line = json.loads(buf.getvalue().strip())
    assert "timestamp" in line
    assert line["level"] == "INFO"
    assert line["message"] == "hello world"


def test_json_formatter_handles_dict_msg():
    logger, buf = _capture_logger()
    logger.info({"event": "test", "extra": 42})
    line = json.loads(buf.getvalue().strip())
    assert line["event"] == "test"
    assert line["extra"] == 42
    assert "timestamp" in line
    assert line["level"] == "INFO"


def test_log_tool_call_emits_required_fields():
    logger, buf = _capture_logger()
    log_tool_call(
        logger,
        session_id="s-123",
        task_id="task-abc",
        tool_name="set_session_value",
    )
    line = json.loads(buf.getvalue().strip())
    assert line["event"] == "tool_call"
    assert line["session_id"] == "s-123"
    assert line["task_id"] == "task-abc"
    assert line["tool_name"] == "set_session_value"
    assert "timestamp" in line
    assert line["level"] == "INFO"
