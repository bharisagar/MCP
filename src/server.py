"""Main application entry point for the stateful MCP server."""

from __future__ import annotations

import datetime
import os
import httpx
import uvicorn
from fastmcp import FastMCP
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from mcp import types as mt
from starlette.requests import Request
from starlette.responses import JSONResponse

from src.health import build_health_response
from src.logging_config import setup_logging
from src.session_store import SessionStore, create_session_store
from src.shutdown import create_sigterm_handler
from src.tools import setup


def get_task_id() -> str:
    """Fetch the ECS task ID from the container metadata endpoint (once at startup)."""
    metadata_uri = os.environ.get("ECS_CONTAINER_METADATA_URI_V4")
    if not metadata_uri:
        return "local"
    try:
        resp = httpx.get(f"{metadata_uri}/task", timeout=2)
        return resp.json().get("TaskARN", "unknown").split("/")[-1]
    except Exception:
        return "unknown"


TASK_ID = get_task_id()


class SessionInitMiddleware(Middleware):
    """Create a session in the store when a new MCP session is initialized."""

    def __init__(self, session_store: SessionStore) -> None:
        self._store = session_store

    async def on_initialize(
        self,
        context: MiddlewareContext[mt.InitializeRequest],
        call_next: CallNext[mt.InitializeRequest, mt.InitializeResult | None],
    ) -> mt.InitializeResult | None:
        result = await call_next(context)
        if context.fastmcp_context is not None:
            session_id = context.fastmcp_context.session_id
            self._store.create_session(session_id)
        return result


def create_app() -> FastMCP:
    """Build and configure the MCP server with all routes and handlers."""
    start_time = datetime.datetime.now(datetime.timezone.utc)
    logger = setup_logging()
    session_store = create_session_store()

    mcp = FastMCP("stateful-mcp-server")
    mcp.add_middleware(SessionInitMiddleware(session_store))

    setup(mcp, session_store, TASK_ID)
    create_sigterm_handler(session_store, logger)

    @mcp.custom_route("/health", methods=["GET"])
    async def health(request: Request) -> JSONResponse:
        return JSONResponse(build_health_response(session_store, start_time))

    return mcp


def main() -> None:
    """Start the MCP server on 0.0.0.0:8000."""
    mcp = create_app()
    stateless_http = os.environ.get("MCP_STATELESS_HTTP", "false").lower() in {
        "1",
        "true",
        "yes",
    }
    app = mcp.http_app(stateless_http=stateless_http)
    uvicorn.run(app, host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
