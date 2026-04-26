"""In-memory session state store keyed by Mcp-Session-Id."""

from __future__ import annotations

from typing import Any


class SessionStore:
    """In-memory session state keyed by Mcp-Session-Id.

    Each session holds a flat dict of key-value pairs accumulated
    across multiple tool calls.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, dict[str, Any]] = {}

    def create_session(self, session_id: str) -> None:
        """Initialize empty state for a new session."""
        self._sessions[session_id] = {}

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        """Retrieve session state, or None if not found."""
        return self._sessions.get(session_id)

    def set_value(self, session_id: str, key: str, value: Any) -> dict[str, Any]:
        """Write a key-value pair into session state. Returns updated state."""
        session = self._sessions[session_id]
        session[key] = value
        return dict(session)

    def get_state(self, session_id: str) -> dict[str, Any]:
        """Read accumulated state for a session."""
        return dict(self._sessions[session_id])

    def active_session_ids(self) -> list[str]:
        """Return list of all active session IDs."""
        return list(self._sessions.keys())

    def active_session_count(self) -> int:
        """Return count of active sessions."""
        return len(self._sessions)
