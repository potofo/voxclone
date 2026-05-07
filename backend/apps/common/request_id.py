"""Request-ID propagation middleware and shared contextvar.

Every inbound HTTP request is tagged with a request id (taken from the
``X-Request-Id`` header when supplied, freshly generated otherwise) and
exposed via a :class:`contextvars.ContextVar` so logs, errors, and outbound
messages can include it transparently. The middleware also echoes the id back
in the response header so clients and Front Door can correlate end-to-end
(Requirements 8.8).
"""
from __future__ import annotations

import contextlib
import contextvars
import re
import uuid
from collections.abc import Callable, Iterator
from typing import Any

from django.http import HttpRequest, HttpResponse

REQUEST_ID_HEADER = "X-Request-Id"
_MAX_REQUEST_ID_LENGTH = 128
_SAFE_CHARS_RE = re.compile(r"[^A-Za-z0-9._\-]")

_request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)


def current_request_id() -> str | None:
    """Return the request id bound to the current async/sync context, if any."""
    return _request_id_var.get()


@contextlib.contextmanager
def bind_request_id(value: str | None) -> Iterator[None]:
    """Temporarily bind ``value`` as the current request id."""
    token = _request_id_var.set(value)
    try:
        yield
    finally:
        _request_id_var.reset(token)


def _normalise_inbound_value(raw: str | None) -> str:
    """Return a safe, length-bounded id, falling back to a fresh UUID4."""
    if not raw:
        return str(uuid.uuid4())
    cleaned = _SAFE_CHARS_RE.sub("", raw).strip()
    if not cleaned or len(cleaned) > _MAX_REQUEST_ID_LENGTH:
        return str(uuid.uuid4())
    return cleaned


class RequestIDMiddleware:
    """Django middleware that ensures every request carries a request id."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        raw = request.headers.get(REQUEST_ID_HEADER)
        request_id = _normalise_inbound_value(raw)
        request.request_id = request_id  # type: ignore[attr-defined]

        with bind_request_id(request_id):
            response = self.get_response(request)
        response[REQUEST_ID_HEADER] = request_id
        return response


def request_id_processor(_logger: Any, _name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """structlog processor that injects the current request id into events."""
    rid = current_request_id()
    if rid is not None:
        event_dict.setdefault("request_id", rid)
    return event_dict


def stamp_outbound(payload: dict[str, Any]) -> dict[str, Any]:
    """Attach the current request id to an outbound message payload (e.g. job message).

    No-op when no request id is currently bound. Callers should treat the
    returned dict as the message body to enqueue.
    """
    rid = current_request_id()
    if rid is not None:
        payload = {**payload, "request_id": rid}
    return payload
