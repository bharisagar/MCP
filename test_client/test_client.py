"""Cookie-aware MCP test client for multi-turn session validation.

Drives long-running MCP sessions against an ALB endpoint and logs every
interaction with structured JSON output.  Designed to detect session
disruptions during ECS rolling deployments.
"""

from __future__ import annotations

import argparse
import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_MSG_ID = 0


def _next_id() -> int:
    global _MSG_ID
    _MSG_ID += 1
    return _MSG_ID


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _log(data: dict[str, Any]) -> None:
    """Print a single structured JSON log line to stdout."""
    print(json.dumps(data, default=str), flush=True)


def _jsonrpc(method: str, params: dict | None = None) -> dict:
    """Build a JSON-RPC 2.0 request envelope."""
    msg: dict[str, Any] = {"jsonrpc": "2.0", "id": _next_id(), "method": method}
    if params is not None:
        msg["params"] = params
    return msg


# ---------------------------------------------------------------------------
# Cookie tracking
# ---------------------------------------------------------------------------

def _cookie_snapshot(jar: httpx.Cookies) -> dict[str, str]:
    """Return a plain dict snapshot of the cookie jar."""
    return {c.name: c.value for c in jar.jar}


def _check_cookie_change(
    prev: dict[str, str],
    current: dict[str, str],
) -> None:
    """Log a warning if any ALB sticky-session cookie changed."""
    for name in current:
        old_val = prev.get(name)
        new_val = current[name]
        if old_val is not None and old_val != new_val:
            _log({
                "timestamp": _now(),
                "event": "session_cookie_changed",
                "cookie_name": name,
                "old_cookie": old_val,
                "new_cookie": new_val,
            })


# ---------------------------------------------------------------------------
# MCP session helpers
# ---------------------------------------------------------------------------

SESSION_ID_HEADER = "Mcp-Session-Id"


def _initialize_session(
    client: httpx.Client,
    endpoint: str,
) -> str | None:
    """Send an MCP initialize request and return the session ID."""
    payload = _jsonrpc("initialize", {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "mcp-test-client", "version": "1.0.0"},
    })
    try:
        resp = client.post(endpoint, json=payload)
    except httpx.HTTPError as exc:
        _log({
            "timestamp": _now(),
            "event": "initialize_failed",
            "error": str(exc),
        })
        return None

    session_id = resp.headers.get(SESSION_ID_HEADER)
    session_source = "server"
    if session_id is None:
        session_id = f"client-{uuid.uuid4().hex}"
        session_source = "client_generated"

    _log({
        "timestamp": _now(),
        "event": "session_initialized",
        "http_status": resp.status_code,
        "session_id": session_id,
        "session_source": session_source,
        "response_body": _safe_json(resp),
    })

    if resp.status_code != 200:
        return None

    # Send initialized notification (no id field — it's a notification).
    notification = {
        "jsonrpc": "2.0",
        "method": "notifications/initialized",
    }
    try:
        client.post(
            endpoint,
            json=notification,
            headers={SESSION_ID_HEADER: session_id},
        )
    except httpx.HTTPError:
        pass  # best-effort

    return session_id


def _safe_json(resp: httpx.Response) -> Any:
    """Try to parse response body as JSON; fall back to text."""
    try:
        return resp.json()
    except Exception:
        return resp.text


def _call_tool(
    client: httpx.Client,
    endpoint: str,
    session_id: str,
    tool_name: str,
    arguments: dict,
) -> tuple[int, Any]:
    """Invoke an MCP tool and return (status_code, parsed_body_or_error)."""
    payload = _jsonrpc("tools/call", {
        "name": tool_name,
        "arguments": arguments,
    })
    headers = {SESSION_ID_HEADER: session_id}
    try:
        resp = client.post(endpoint, json=payload, headers=headers)
        return resp.status_code, _safe_json(resp)
    except httpx.HTTPError as exc:
        return 0, {"error": str(exc)}


# ---------------------------------------------------------------------------
# Main session loop
# ---------------------------------------------------------------------------


def run_session(endpoint: str, num_calls: int, delay: float) -> None:
    """Execute a multi-turn MCP session, logging every interaction."""
    client = httpx.Client(
        follow_redirects=True,
        timeout=30.0,
        headers={"Accept": "application/json, text/event-stream"},
    )

    _log({
        "timestamp": _now(),
        "event": "client_started",
        "endpoint": endpoint,
        "num_calls": num_calls,
        "delay": delay,
    })

    session_id = _initialize_session(client, endpoint)
    if session_id is None:
        _log({"timestamp": _now(), "event": "abort", "reason": "failed to initialize session"})
        client.close()
        return

    prev_cookies = _cookie_snapshot(client.cookies)

    for call_number in range(1, num_calls + 1):
        # --- set_session_value -------------------------------------------
        status, body = _call_tool(
            client, endpoint, session_id,
            "set_session_value",
            {"key": f"seq_{call_number}", "value": f"call_{call_number}"},
        )
        _log({
            "timestamp": _now(),
            "call_number": call_number,
            "tool": "set_session_value",
            "http_status": status,
            "session_id": session_id,
            **({"response_body": body} if status == 200 else {"error": body}),
        })

        cur_cookies = _cookie_snapshot(client.cookies)
        _check_cookie_change(prev_cookies, cur_cookies)
        prev_cookies = cur_cookies

        # --- delay -------------------------------------------------------
        if delay > 0:
            time.sleep(delay)

        # --- get_session_state -------------------------------------------
        status, body = _call_tool(
            client, endpoint, session_id,
            "get_session_state",
            {},
        )
        _log({
            "timestamp": _now(),
            "call_number": call_number,
            "tool": "get_session_state",
            "http_status": status,
            "session_id": session_id,
            **({"response_body": body} if status == 200 else {"error": body}),
        })

        cur_cookies = _cookie_snapshot(client.cookies)
        _check_cookie_change(prev_cookies, cur_cookies)
        prev_cookies = cur_cookies

    _log({
        "timestamp": _now(),
        "event": "session_complete",
        "session_id": session_id,
        "total_calls": num_calls,
    })
    client.close()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Cookie-aware MCP test client for multi-turn sessions",
    )
    parser.add_argument(
        "--endpoint",
        required=True,
        help="ALB endpoint URL (e.g. http://alb-dns/mcp)",
    )
    parser.add_argument(
        "--calls",
        type=int,
        default=10,
        help="Number of tool-call rounds (default: 10)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Seconds between calls (default: 1.0)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    run_session(args.endpoint, args.calls, args.delay)


if __name__ == "__main__":
    main()
