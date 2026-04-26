"""Structured JSON logging configuration for the MCP server."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any


class _JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
        }
        # Merge any extra fields attached to the record.
        if isinstance(record.msg, dict):
            payload.update(record.msg)
        else:
            payload["message"] = record.getMessage()
        return json.dumps(payload, default=str)


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure and return the application logger with JSON output.

    Call once at startup.  All subsequent ``logging.getLogger("mcp")``
    calls will share this configuration.
    """
    logger = logging.getLogger("mcp")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(_JsonFormatter())
        logger.addHandler(handler)
    logger.setLevel(level)
    return logger


def log_tool_call(
    logger: logging.Logger,
    *,
    session_id: str,
    task_id: str,
    tool_name: str,
) -> None:
    """Emit a structured log entry for a tool invocation.

    Fields: timestamp, level, event, session_id, task_id, tool_name.
    """
    logger.info(
        {
            "event": "tool_call",
            "session_id": session_id,
            "task_id": task_id,
            "tool_name": tool_name,
        }
    )
