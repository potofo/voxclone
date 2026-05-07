"""Tests for request-id middleware and contextvar plumbing (Requirements 8.8, 10.6)."""
from __future__ import annotations

import re

import pytest
from django.http import HttpResponse
from django.test import RequestFactory

from apps.common.request_id import (
    REQUEST_ID_HEADER,
    RequestIDMiddleware,
    bind_request_id,
    current_request_id,
)

UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


@pytest.fixture
def get_response():
    """Stand-in for the next middleware/view; echoes nothing."""

    def _get_response(_request):
        return HttpResponse(status=204)

    return _get_response


@pytest.fixture
def factory() -> RequestFactory:
    return RequestFactory()


class TestRequestIDMiddleware:
    def test_inherits_request_id_from_inbound_header(
        self, factory: RequestFactory, get_response
    ) -> None:
        middleware = RequestIDMiddleware(get_response)
        request = factory.get("/health", headers={"x-request-id": "abc-123"})
        response = middleware(request)
        assert request.request_id == "abc-123"
        assert response[REQUEST_ID_HEADER] == "abc-123"

    def test_generates_uuid_when_header_absent(
        self, factory: RequestFactory, get_response
    ) -> None:
        middleware = RequestIDMiddleware(get_response)
        request = factory.get("/health")
        response = middleware(request)
        assert UUID_RE.match(request.request_id)
        assert response[REQUEST_ID_HEADER] == request.request_id

    def test_rejects_overly_long_header(
        self, factory: RequestFactory, get_response
    ) -> None:
        middleware = RequestIDMiddleware(get_response)
        request = factory.get(
            "/health", headers={"x-request-id": "x" * 200}
        )
        response = middleware(request)
        # Untrusted overly-long values are replaced with a fresh UUID.
        assert UUID_RE.match(request.request_id)
        assert response[REQUEST_ID_HEADER] == request.request_id

    def test_strips_unsafe_characters_in_inbound_header(
        self, factory: RequestFactory, get_response
    ) -> None:
        middleware = RequestIDMiddleware(get_response)
        request = factory.get("/health", headers={"x-request-id": "abc\r\n123"})
        response = middleware(request)
        # CR/LF is dropped; safe chars retained.
        assert request.request_id == "abc123"
        assert "\r" not in response[REQUEST_ID_HEADER]
        assert "\n" not in response[REQUEST_ID_HEADER]


class TestRequestIDContextVar:
    def test_current_request_id_unset_outside_middleware(self) -> None:
        # Reset to a known state by binding None implicitly.
        with bind_request_id(None):
            assert current_request_id() is None

    def test_current_request_id_returns_bound_value(self) -> None:
        with bind_request_id("rid-1"):
            assert current_request_id() == "rid-1"

    def test_bind_request_id_is_scoped_to_block(self) -> None:
        with bind_request_id("outer"):
            with bind_request_id("inner"):
                assert current_request_id() == "inner"
            assert current_request_id() == "outer"

    def test_middleware_binds_request_id_during_processing(
        self, factory: RequestFactory
    ) -> None:
        captured: dict[str, str | None] = {}

        def get_response(_request):
            captured["rid"] = current_request_id()
            return HttpResponse(status=204)

        middleware = RequestIDMiddleware(get_response)
        middleware(factory.get("/health", headers={"x-request-id": "rid-mw"}))
        assert captured["rid"] == "rid-mw"

    def test_request_id_unbinds_after_response(
        self, factory: RequestFactory
    ) -> None:
        middleware = RequestIDMiddleware(lambda r: HttpResponse(status=204))
        middleware(factory.get("/health", headers={"x-request-id": "rid-x"}))
        assert current_request_id() is None


class TestStampOutbound:
    def test_adds_request_id_when_bound(self) -> None:
        from apps.common.request_id import stamp_outbound

        with bind_request_id("rid-out"):
            stamped = stamp_outbound({"job_id": "job_abc"})
        assert stamped == {"job_id": "job_abc", "request_id": "rid-out"}

    def test_returns_payload_unchanged_when_no_request_id_bound(self) -> None:
        from apps.common.request_id import stamp_outbound

        with bind_request_id(None):
            stamped = stamp_outbound({"job_id": "job_abc"})
        assert stamped == {"job_id": "job_abc"}

    def test_does_not_mutate_input(self) -> None:
        from apps.common.request_id import stamp_outbound

        original = {"job_id": "job_abc"}
        with bind_request_id("rid-1"):
            stamped = stamp_outbound(original)
        assert original == {"job_id": "job_abc"}
        assert stamped is not original
