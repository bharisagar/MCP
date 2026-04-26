"""SIGTERM signal handler for graceful ECS task shutdown."""

from __future__ import annotations

import logging
import signal
import sys
import time
import types

from src.session_store import SessionStore


def create_sigterm_handler(
    session_store: SessionStore,
    logger: logging.Logger | None = None,
) -> None:
    """Register a SIGTERM handler that logs active sessions and drains gracefully.

    The returned handler:
    1. Logs ``sigterm_received`` with active session IDs and count.
    2. Sleeps 25 s so in-flight requests can complete.
    3. Logs ``shutdown_complete`` and calls ``sys.exit(0)``.

    Parameters
    ----------
    session_store:
        The application session store used to enumerate active sessions.
    logger:
        Logger instance.  Falls back to ``logging.getLogger("mcp")``.
    """
    if logger is None:
        logger = logging.getLogger("mcp")

    def _handler(signum: int, frame: types.FrameType | None) -> None:
        logger.info(
            {
                "event": "sigterm_received",
                "active_session_ids": session_store.active_session_ids(),
                "active_session_count": session_store.active_session_count(),
            }
        )

        time.sleep(25)

        logger.info({"event": "shutdown_complete"})
        sys.exit(0)

    signal.signal(signal.SIGTERM, _handler)
