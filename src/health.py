"""Health check endpoint logic for the MCP server."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import httpx

from src.session_store import SessionStore


def _get_ecs_task_id() -> str:
    """Fetch the ECS task ID from the container metadata endpoint.

    Returns ``"unknown"`` when the metadata URI is not set or the
    request fails (e.g. running locally).
    """
    metadata_uri = os.environ.get("ECS_CONTAINER_METADATA_URI_V4")
    if not metadata_uri:
        return "unknown"
    try:
        resp = httpx.get(f"{metadata_uri}/task", timeout=2)
        resp.raise_for_status()
        data = resp.json()
        return data.get("TaskARN", "unknown")
    except Exception:
        return "unknown"


def build_health_response(
    session_store: SessionStore,
    start_time: datetime,
) -> dict:
    """Return the JSON-serialisable health payload.

    Fields: status, task_id, start_time (ISO 8601), active_sessions.
    """
    return {
        "status": "healthy",
        "task_id": _get_ecs_task_id(),
        "start_time": start_time.isoformat(),
        "active_sessions": session_store.active_session_count(),
        "session_store": session_store.backend_name,
    }
