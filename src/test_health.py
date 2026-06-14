"""Tests for the health check endpoint logic."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

from src.health import build_health_response, _get_ecs_task_id
from src.session_store import InMemorySessionStore


def test_health_response_contains_required_fields():
    store = InMemorySessionStore()
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    resp = build_health_response(store, start)
    assert resp["status"] == "healthy"
    assert "task_id" in resp
    assert resp["start_time"] == start.isoformat()
    assert resp["active_sessions"] == 0
    assert resp["session_store"] == "memory"


def test_health_response_counts_sessions():
    store = InMemorySessionStore()
    store.create_session("a")
    store.create_session("b")
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    resp = build_health_response(store, start)
    assert resp["active_sessions"] == 2


def test_get_ecs_task_id_returns_unknown_when_env_unset():
    with patch.dict("os.environ", {}, clear=True):
        assert _get_ecs_task_id() == "unknown"


def test_get_ecs_task_id_returns_unknown_on_request_failure():
    with patch.dict("os.environ", {"ECS_CONTAINER_METADATA_URI_V4": "http://169.254.170.2/v4"}):
        # No actual metadata endpoint running — should fall back gracefully.
        assert _get_ecs_task_id() == "unknown"
