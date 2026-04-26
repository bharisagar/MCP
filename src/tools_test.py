"""Unit tests for MCP tools."""

from __future__ import annotations

import pytest
from fastmcp import FastMCP
from mcp import McpError
from unittest.mock import AsyncMock, PropertyMock

from src.session_store import SessionStore
from src import tools


@pytest.fixture(autouse=True)
def _wire_tools():
    """Set up a fresh MCP instance and session store for each test."""
    mcp = FastMCP("test")
    store = SessionStore()
    tools.setup(mcp, store)
    yield
    # Reset module-level state.
    tools.mcp = None
    tools.session_store = None


def _make_ctx(session_id: str):
    """Create a mock context with the given session_id."""
    ctx = AsyncMock()
    type(ctx).session_id = PropertyMock(return_value=session_id)
    return ctx


@pytest.mark.asyncio
async def test_set_session_value_returns_updated_state():
    tools.session_store.create_session("s1")
    ctx = _make_ctx("s1")
    result = await tools.set_session_value("color", "blue", ctx)
    assert result == {"session_id": "s1", "state": {"color": "blue"}}


@pytest.mark.asyncio
async def test_set_session_value_accumulates():
    tools.session_store.create_session("s1")
    ctx = _make_ctx("s1")
    await tools.set_session_value("a", "1", ctx)
    result = await tools.set_session_value("b", "2", ctx)
    assert result == {"session_id": "s1", "state": {"a": "1", "b": "2"}}


@pytest.mark.asyncio
async def test_get_session_state_returns_all_pairs():
    tools.session_store.create_session("s1")
    ctx = _make_ctx("s1")
    await tools.set_session_value("x", "10", ctx)
    result = await tools.get_session_state(ctx)
    assert result == {"session_id": "s1", "state": {"x": "10"}}


@pytest.mark.asyncio
async def test_get_session_state_empty_session():
    tools.session_store.create_session("s1")
    ctx = _make_ctx("s1")
    result = await tools.get_session_state(ctx)
    assert result == {"session_id": "s1", "state": {}}


@pytest.mark.asyncio
async def test_set_session_value_unknown_session_raises_404():
    ctx = _make_ctx("unknown")
    with pytest.raises(McpError) as exc_info:
        await tools.set_session_value("k", "v", ctx)
    assert exc_info.value.error.code == 404
    assert exc_info.value.error.data["error"] == "session_not_found"
    assert exc_info.value.error.data["session_id"] == "unknown"


@pytest.mark.asyncio
async def test_get_session_state_unknown_session_raises_404():
    ctx = _make_ctx("unknown")
    with pytest.raises(McpError) as exc_info:
        await tools.get_session_state(ctx)
    assert exc_info.value.error.code == 404
    assert exc_info.value.error.data["error"] == "session_not_found"
    assert exc_info.value.error.data["session_id"] == "unknown"
