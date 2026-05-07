"""Tests for structured logging configuration (Requirements 8.5, 8.8)."""
from __future__ import annotations

import io
import json
import logging

from apps.common.logging import configure_structlog, get_logger
from apps.common.request_id import bind_request_id


def _capture_log_line(emit) -> dict:
    buffer = io.StringIO()
    root = logging.getLogger()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(logging.Formatter("%(message)s"))
    # Replace existing handlers temporarily so we capture exactly one line.
    original = root.handlers[:]
    root.handlers = [handler]
    try:
        emit()
    finally:
        root.handlers = original
    return json.loads(buffer.getvalue().strip().splitlines()[-1])


class TestConfigureStructlog:
    def test_emits_json_with_service_and_level(self) -> None:
        configure_structlog(service="backend", level="INFO")
        log = get_logger("test")
        record = _capture_log_line(lambda: log.info("hello", foo="bar"))
        assert record["event"] == "hello"
        assert record["service"] == "backend"
        assert record["level"] == "info"
        assert record["foo"] == "bar"
        assert "timestamp" in record

    def test_emits_request_id_when_bound(self) -> None:
        configure_structlog(service="backend", level="INFO")
        log = get_logger("test")
        with bind_request_id("rid-9"):
            record = _capture_log_line(lambda: log.info("processed"))
        assert record["request_id"] == "rid-9"

    def test_omits_request_id_when_not_bound(self) -> None:
        configure_structlog(service="backend", level="INFO")
        log = get_logger("test")
        record = _capture_log_line(lambda: log.info("no-rid"))
        assert "request_id" not in record

    def test_respects_configured_level(self) -> None:
        configure_structlog(service="backend", level="WARNING")
        log = get_logger("test")
        # DEBUG/INFO are filtered out; WARNING gets through.
        buffer = io.StringIO()
        root = logging.getLogger()
        handler = logging.StreamHandler(buffer)
        original = root.handlers[:]
        root.handlers = [handler]
        try:
            log.info("ignored")
            log.warning("kept")
        finally:
            root.handlers = original
        lines = [line for line in buffer.getvalue().splitlines() if line.strip()]
        events = [json.loads(line) for line in lines]
        assert all(e["event"] != "ignored" for e in events)
        assert any(e["event"] == "kept" for e in events)
