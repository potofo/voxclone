"""Tests for the RFC 7807 DRF exception handler (Requirements 8.7)."""
from __future__ import annotations

import pytest
from django.http import Http404
from rest_framework import exceptions as drf_exc

from apps.common.errors import ErrorCode, ProblemDetailException
from apps.common.exceptions import (
    PROBLEM_CONTENT_TYPE,
    problem_detail_exception_handler,
)
from apps.common.request_id import bind_request_id


def _handle(exc: Exception, *, request_id: str | None = "rid-test"):
    with bind_request_id(request_id):
        return problem_detail_exception_handler(exc, context={})


class TestExceptionHandlerCoreFields:
    def test_includes_required_problem_details_fields(self) -> None:
        response = _handle(
            ProblemDetailException(ErrorCode.REF_TEXT_REQUIRED, "ref_text required"),
            request_id="rid-1",
        )
        assert response.status_code == 400
        assert response.headers["Content-Type"].startswith(PROBLEM_CONTENT_TYPE)
        body = response.data
        assert body["code"] == "REF_TEXT_REQUIRED"
        assert body["status"] == 400
        assert body["title"] == "Reference text is required"
        assert body["detail"] == "ref_text required"
        assert body["request_id"] == "rid-1"
        assert body["type"].endswith("/REF_TEXT_REQUIRED")

    def test_request_id_falls_back_to_empty_when_unbound(self) -> None:
        response = _handle(
            ProblemDetailException(ErrorCode.NOT_FOUND, "missing"),
            request_id=None,
        )
        assert response.data["request_id"] == ""


class TestExceptionHandlerMapping:
    def test_throttled_maps_to_rate_limited_with_retry_after(self) -> None:
        response = _handle(drf_exc.Throttled(wait=42))
        assert response.status_code == 429
        assert response.data["code"] == "RATE_LIMITED"
        assert response.headers["Retry-After"] == "42"

    def test_not_authenticated_maps_to_unauthorized(self) -> None:
        response = _handle(drf_exc.NotAuthenticated())
        assert response.status_code == 401
        assert response.data["code"] == "UNAUTHORIZED"

    def test_authentication_failed_maps_to_unauthorized(self) -> None:
        response = _handle(drf_exc.AuthenticationFailed("bad token"))
        assert response.status_code == 401
        assert response.data["code"] == "UNAUTHORIZED"

    def test_permission_denied_maps_to_forbidden(self) -> None:
        response = _handle(drf_exc.PermissionDenied("nope"))
        assert response.status_code == 403
        assert response.data["code"] == "FORBIDDEN"

    @pytest.mark.parametrize("exc", [drf_exc.NotFound(), Http404("missing")])
    def test_not_found_variants_map(self, exc: Exception) -> None:
        response = _handle(exc)
        assert response.status_code == 404
        assert response.data["code"] == "NOT_FOUND"

    def test_unknown_exception_maps_to_internal_error(self) -> None:
        response = _handle(RuntimeError("kaboom"))
        assert response.status_code == 500
        assert response.data["code"] == "INTERNAL_ERROR"


class TestExceptionHandlerProblemDetailExceptionExtra:
    def test_extra_fields_merged_into_response(self) -> None:
        exc = ProblemDetailException(
            ErrorCode.PAYLOAD_TOO_LARGE,
            "file too big",
            extra={"max_bytes": 20 * 1024 * 1024},
        )
        response = _handle(exc)
        assert response.status_code == 413
        assert response.data["max_bytes"] == 20 * 1024 * 1024
