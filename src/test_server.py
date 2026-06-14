"""Unit tests for the MCP server entry point."""

from __future__ import annotations

import signal

from starlette.testclient import TestClient

from src.server import create_app


class TestCreateApp:
    """Tests for the create_app factory."""

    def test_health_endpoint_returns_200(self) -> None:
        mcp = create_app()
        app = mcp.http_app(stateless_http=False)
        client = TestClient(app)
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "healthy"
        assert "task_id" in body
        assert "start_time" in body
        assert "active_sessions" in body
        assert body["session_store"] == "memory"

    def test_health_endpoint_active_sessions_starts_at_zero(self) -> None:
        mcp = create_app()
        app = mcp.http_app(stateless_http=False)
        client = TestClient(app)
        resp = client.get("/health")
        assert resp.json()["active_sessions"] == 0

    def test_mcp_endpoint_exists(self) -> None:
        mcp = create_app()
        app = mcp.http_app(stateless_http=False)
        routes = [r.path for r in app.routes]
        assert "/mcp" in routes

    def test_sigterm_handler_registered(self) -> None:
        create_app()
        handler = signal.getsignal(signal.SIGTERM)
        assert callable(handler)
        assert handler is not signal.SIG_DFL
