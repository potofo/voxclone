"""DRF exception handler that emits RFC 7807 Problem Details (Requirements 8.7).

Mapping rules:

* :class:`ProblemDetailException` propagates its configured code/status.
* ``Throttled`` -> ``RATE_LIMITED`` with ``Retry-After`` header.
* ``NotAuthenticated`` / ``AuthenticationFailed`` -> ``UNAUTHORIZED``.
* ``PermissionDenied`` -> ``FORBIDDEN``.
* ``NotFound`` / ``Http404`` -> ``NOT_FOUND``.
* ``MethodNotAllowed`` / generic 4xx -> mapped by status code.
* Anything else surfaces as ``INTERNAL_ERROR`` (500).
"""
from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import Http404, JsonResponse
from rest_framework import exceptions as drf_exc

from apps.common.errors import (
    DEFAULT_TYPE_BASE_URL,
    ErrorCode,
    ProblemDetailException,
    build_problem_details,
)
from apps.common.request_id import current_request_id

PROBLEM_CONTENT_TYPE = "application/problem+json"


def problem_detail_exception_handler(
    exc: Exception, context: dict[str, Any]
) -> JsonResponse | None:
    """Return a Problem Details response for the given exception.

    We return a plain Django :class:`JsonResponse` rather than a DRF
    ``Response`` so the negotiated content-type set in the handler survives
    DRF's ``finalize_response`` pipeline (which would otherwise reset it back
    to ``application/json``).
    """
    code, detail, retry_after = _classify(exc)
    type_base_url = getattr(settings, "PROBLEM_DETAILS_TYPE_BASE_URL", DEFAULT_TYPE_BASE_URL)
    extra = exc.extra if isinstance(exc, ProblemDetailException) else None
    payload = build_problem_details(
        code,
        detail=detail,
        request_id=current_request_id(),
        type_base_url=type_base_url,
        extra=extra,
    )
    response = JsonResponse(
        payload,
        status=code.http_status,
        content_type=PROBLEM_CONTENT_TYPE,
    )
    # Mirror DRF Response.data so existing unit tests can introspect the body.
    response.data = payload
    if retry_after is not None:
        response["Retry-After"] = str(retry_after)
    return response


def _classify(exc: Exception) -> tuple[ErrorCode, str, int | None]:
    if isinstance(exc, ProblemDetailException):
        return exc.code, exc.detail, exc.retry_after
    if isinstance(exc, drf_exc.Throttled):
        retry_after = int(exc.wait) if exc.wait is not None else None
        return ErrorCode.RATE_LIMITED, exc.detail or "Rate limit exceeded", retry_after
    if isinstance(exc, drf_exc.NotAuthenticated | drf_exc.AuthenticationFailed):
        return ErrorCode.UNAUTHORIZED, str(exc.detail), None
    if isinstance(exc, drf_exc.PermissionDenied):
        return ErrorCode.FORBIDDEN, str(exc.detail), None
    if isinstance(exc, drf_exc.NotFound | Http404):
        return ErrorCode.NOT_FOUND, str(getattr(exc, "detail", "Not found")), None
    if isinstance(exc, drf_exc.MethodNotAllowed):
        return ErrorCode.NOT_FOUND, str(exc.detail), None
    if isinstance(exc, drf_exc.UnsupportedMediaType):
        return ErrorCode.INVALID_AUDIO_FORMAT, str(exc.detail), None
    if isinstance(exc, drf_exc.ValidationError):
        code = (
            ErrorCode.TEXT_TOO_LONG
            if "too_long" in str(exc.detail)
            else ErrorCode.REF_TEXT_REQUIRED
        )
        return code, _format_validation_detail(exc), None
    if isinstance(exc, drf_exc.APIException):
        # Fall back on status code mapping for unknown DRF API exceptions.
        return _map_status(exc.status_code, str(exc.detail))
    return ErrorCode.INTERNAL_ERROR, "Internal server error", None


def _map_status(status_code: int, detail: str) -> tuple[ErrorCode, str, int | None]:
    if status_code == 401:
        return ErrorCode.UNAUTHORIZED, detail, None
    if status_code == 403:
        return ErrorCode.FORBIDDEN, detail, None
    if status_code == 404:
        return ErrorCode.NOT_FOUND, detail, None
    if status_code == 409:
        return ErrorCode.JOB_ALREADY_FINISHED, detail, None
    if status_code == 413:
        return ErrorCode.PAYLOAD_TOO_LARGE, detail, None
    if status_code == 429:
        return ErrorCode.RATE_LIMITED, detail, None
    if status_code == 503:
        return ErrorCode.GPU_UNAVAILABLE, detail, None
    if status_code == 504:
        return ErrorCode.INFERENCE_TIMEOUT, detail, None
    return ErrorCode.INTERNAL_ERROR, detail, None


def _format_validation_detail(exc: drf_exc.ValidationError) -> str:
    detail = exc.detail
    if isinstance(detail, list | tuple):
        return "; ".join(str(item) for item in detail)
    if isinstance(detail, dict):
        return "; ".join(f"{field}: {value}" for field, value in detail.items())
    return str(detail)
