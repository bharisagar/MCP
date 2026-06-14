"""Unit tests for the SIGTERM shutdown handler."""

from __future__ import annotations

import io
import json
import logging
import signal
from unittest.mock import patch

import pytest

from src.session_store import InMemorySessionStore, SessionStore
from src.shutdown import create_sigterm_handler


@pytest.fixture()
def store() -> SessionStore:
    return InMemorySessionStore()


@pytest.fixture()
def json_logger() -> tuple[logging.Logger, io.StringIO]:
    """Create a fresh logger with a JSON formatter writing to a StringIO buffer."""
    from src.logging_config import _JsonFormatter

    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(_JsonFormatter())

    logger = logging.getLogger("mcp.test.shutdown")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger, buf


class TestCreateSigtermHandler:
    """Tests for create_sigterm_handler."""

    def test_registers_sigterm_handler(
        self, store: SessionStore, json_logger: tuple[logging.Logger, io.StringIO]
    ) -> None:
        logger, _ = json_logger
        create_sigterm_handler(store, logger)
        handler = signal.getsignal(signal.SIGTERM)
        assert callable(handler)
        assert handler is not signal.SIG_DFL

    def test_logs_sigterm_received_with_session_info(
        self, store: SessionStore, json_logger: tuple[logging.Logger, io.StringIO]
    ) -> None:
        logger, buf = json_logger
        store.create_session("sess-1")
        store.create_session("sess-2")
        create_sigterm_handler(store, logger)
        handler = signal.getsignal(signal.SIGTERM)

        with patch("src.shutdown.time.sleep"), pytest.raises(SystemExit):
            handler(signal.SIGTERM, None)

        lines = [json.loads(line) for line in buf.getvalue().strip().splitlines()]
        sigterm_log = lines[0]
        assert sigterm_log["event"] == "sigterm_received"
        assert sorted(sigterm_log["active_session_ids"]) == ["sess-1", "sess-2"]
        assert sigterm_log["active_session_count"] == 2

    def test_sleeps_25_seconds(
        self, store: SessionStore, json_logger: tuple[logging.Logger, io.StringIO]
    ) -> None:
        logger, _ = json_logger
        create_sigterm_handler(store, logger)
        handler = signal.getsignal(signal.SIGTERM)

        with patch("src.shutdown.time.sleep") as mock_sleep, pytest.raises(SystemExit):
            handler(signal.SIGTERM, None)

        mock_sleep.assert_called_once_with(25)

    def test_logs_shutdown_complete_after_sleep(
        self, store: SessionStore, json_logger: tuple[logging.Logger, io.StringIO]
    ) -> None:
        logger, buf = json_logger
        create_sigterm_handler(store, logger)
        handler = signal.getsignal(signal.SIGTERM)

        with patch("src.shutdown.time.sleep"), pytest.raises(SystemExit):
            handler(signal.SIGTERM, None)

        lines = [json.loads(line) for line in buf.getvalue().strip().splitlines()]
        shutdown_log = lines[-1]
        assert shutdown_log["event"] == "shutdown_complete"
        assert "timestamp" in shutdown_log

    def test_calls_sys_exit_zero(
        self, store: SessionStore, json_logger: tuple[logging.Logger, io.StringIO]
    ) -> None:
        logger, _ = json_logger
        create_sigterm_handler(store, logger)
        handler = signal.getsignal(signal.SIGTERM)

        with patch("src.shutdown.time.sleep"), pytest.raises(SystemExit) as exc_info:
            handler(signal.SIGTERM, None)

        assert exc_info.value.code == 0

    def test_uses_default_mcp_logger_when_none(self, store: SessionStore) -> None:
        create_sigterm_handler(store)
        handler = signal.getsignal(signal.SIGTERM)
        assert callable(handler)

    def test_empty_store_logs_empty_sessions(
        self, store: SessionStore, json_logger: tuple[logging.Logger, io.StringIO]
    ) -> None:
        logger, buf = json_logger
        create_sigterm_handler(store, logger)
        handler = signal.getsignal(signal.SIGTERM)

        with patch("src.shutdown.time.sleep"), pytest.raises(SystemExit):
            handler(signal.SIGTERM, None)

        lines = [json.loads(line) for line in buf.getvalue().strip().splitlines()]
        sigterm_log = lines[0]
        assert sigterm_log["active_session_ids"] == []
        assert sigterm_log["active_session_count"] == 0
