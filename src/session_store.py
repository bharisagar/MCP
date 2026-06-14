"""Session state stores keyed by Mcp-Session-Id."""

from __future__ import annotations

import json
import os
from typing import Any


SESSION_TTL_SECONDS = int(os.environ.get("SESSION_TTL_SECONDS", "86400"))


class SessionStore:
    """Common interface for session state stores."""

    backend_name = "base"

    def create_session(self, session_id: str) -> None:
        raise NotImplementedError

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    def set_value(self, session_id: str, key: str, value: Any) -> dict[str, Any]:
        raise NotImplementedError

    def get_state(self, session_id: str) -> dict[str, Any]:
        raise NotImplementedError

    def active_session_ids(self) -> list[str]:
        raise NotImplementedError

    def active_session_count(self) -> int:
        return len(self.active_session_ids())


class InMemorySessionStore(SessionStore):
    """In-memory session state keyed by Mcp-Session-Id.

    Each session holds a flat dict of key-value pairs accumulated
    across multiple tool calls.
    """

    backend_name = "memory"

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
        """Return count of active sessions without copying the key list."""
        return len(self._sessions)


class RedisSessionStore(SessionStore):
    """Redis-backed session state shared by all ECS tasks.

    This store is the production-safe option for rolling ECS deployments:
    new tasks can continue serving an existing ``Mcp-Session-Id`` because the
    session data is not tied to one Fargate task's memory.
    """

    backend_name = "redis"

    def __init__(
        self,
        redis_url: str,
        ttl_seconds: int = SESSION_TTL_SECONDS,
        client: Any | None = None,
    ) -> None:
        if client is None:
            from redis import Redis

            client = Redis.from_url(redis_url, decode_responses=True)
        self._redis = client
        self._ttl_seconds = ttl_seconds

    def _meta_key(self, session_id: str) -> str:
        return f"mcp:session:{session_id}:meta"

    def _state_key(self, session_id: str) -> str:
        return f"mcp:session:{session_id}:state"

    def _touch(self, session_id: str) -> None:
        self._redis.expire(self._meta_key(session_id), self._ttl_seconds)
        self._redis.expire(self._state_key(session_id), self._ttl_seconds)

    def create_session(self, session_id: str) -> None:
        """Initialize or refresh a session marker."""
        meta_key = self._meta_key(session_id)
        self._redis.hset(meta_key, mapping={"session_id": session_id})
        self._redis.expire(meta_key, self._ttl_seconds)

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        """Retrieve session state, or None if not found."""
        if not self._redis.exists(self._meta_key(session_id)):
            return None
        self._touch(session_id)
        return self.get_state(session_id)

    def set_value(self, session_id: str, key: str, value: Any) -> dict[str, Any]:
        """Write a key-value pair into session state. Returns updated state."""
        if not self._redis.exists(self._meta_key(session_id)):
            raise KeyError(session_id)
        self._redis.hset(self._state_key(session_id), key, json.dumps(value))
        self._touch(session_id)
        return self.get_state(session_id)

    def get_state(self, session_id: str) -> dict[str, Any]:
        """Read accumulated state for a session."""
        raw_state = self._redis.hgetall(self._state_key(session_id))
        return {key: json.loads(value) for key, value in raw_state.items()}

    def active_session_ids(self) -> list[str]:
        """Return list of all active session IDs."""
        prefix = "mcp:session:"
        suffix = ":meta"
        return sorted(
            key.removeprefix(prefix).removesuffix(suffix)
            for key in self._redis.scan_iter(f"{prefix}*{suffix}")
        )


def create_session_store() -> SessionStore:
    """Create the configured session store.

    Set ``REDIS_URL`` in ECS to use ElastiCache/MemoryDB. When unset, the app
    keeps the original in-memory behavior for local development and the failure
    demonstration.
    """
    redis_url = os.environ.get("REDIS_URL")
    if redis_url:
        return RedisSessionStore(redis_url)
    return InMemorySessionStore()
