"""MCP tools for reading and writing per-session state."""

from __future__ import annotations

from fastmcp import Context, FastMCP
from mcp import ErrorData, McpError

from src.session_store import SessionStore

# Module-level references wired by setup().
mcp: FastMCP | None = None
session_store: SessionStore | None = None
task_id: str = "unknown"


def setup(mcp_instance: FastMCP, store: SessionStore, ecs_task_id: str = "unknown") -> None:
    """Wire the MCP instance and session store, then register tools."""
    global mcp, session_store, task_id
    mcp = mcp_instance
    session_store = store
    task_id = ecs_task_id

    # Register tools after the mcp instance is available.
    mcp.tool()(set_session_value)
    mcp.tool()(get_session_state)


def _require_session(session_id: str) -> dict:
    """Return session state or raise an MCP 404 error."""
    assert session_store is not None
    state = session_store.get_session(session_id)
    if state is None:
        raise McpError(
            ErrorData(
                code=404,
                message="session_not_found",
                data={"error": "session_not_found", "session_id": session_id},
            )
        )
    return state


def _ensure_session(session_id: str) -> None:
    """Create a missing session before the first write.

    In stateless Streamable HTTP mode, the transport does not keep an SDK-level
    session registry. A client-provided ``Mcp-Session-Id`` becomes the logical
    session key, and the first write initializes it in Redis.
    """
    assert session_store is not None
    if session_store.get_session(session_id) is None:
        session_store.create_session(session_id)


async def set_session_value(key: str, value: str, ctx: Context) -> dict:
    """Write a key-value pair into the current session's state.

    Args:
        key: The key to store.
        value: The value to associate with the key.

    Returns:
        The updated session state dict including the session_id.
    """
    assert session_store is not None
    session_id: str = ctx.session_id
    _ensure_session(session_id)
    updated = session_store.set_value(session_id, key, value)
    return {"session_id": session_id, "task_id": task_id, "state": updated}


async def get_session_state(ctx: Context) -> dict:
    """Read the accumulated state for the current session.

    Returns:
        The full session state dict with all key-value pairs and the session_id.
    """
    assert session_store is not None
    session_id: str = ctx.session_id
    _require_session(session_id)
    state = session_store.get_state(session_id)
    return {"session_id": session_id, "task_id": task_id, "state": state}
