"""Structured logging configuration.

Configures structlog so every log line emitted from Backend (and the inference
worker, via a parallel module) carries ``request_id``, ``service``,
``timestamp``, and ``level`` fields in JSON form. Suitable for ingestion by
Azure Monitor / Log Analytics where queries pivot on ``request_id``
(Requirements 8.5, 8.8).
"""
from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

from apps.common.request_id import request_id_processor


def configure_structlog(*, service: str, level: str = "INFO") -> None:
    """Idempotently configure structlog and the stdlib logging bridge."""
    log_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
        force=True,
    )

    timestamper = structlog.processors.TimeStamper(fmt="iso", utc=True)

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        request_id_processor,
        _service_processor(service),
        timestamper,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def _service_processor(service: str) -> structlog.types.Processor:
    def add_service(_logger: Any, _name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
        event_dict.setdefault("service", service)
        return event_dict

    return add_service


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a configured structlog bound logger."""
    return structlog.get_logger(name)
