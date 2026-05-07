"""Error catalogue and Problem Details (RFC 7807) builder (Requirements 8.7)."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


@dataclass(frozen=True)
class _CodeMeta:
    http_status: int
    title: str


class ErrorCode(StrEnum):
    """Application-level error codes mapped to HTTP statuses (design.md)."""

    INVALID_AUDIO_FORMAT = "INVALID_AUDIO_FORMAT"
    REF_TEXT_REQUIRED = "REF_TEXT_REQUIRED"
    INVALID_PROFILE_FORMAT = "INVALID_PROFILE_FORMAT"
    TEXT_TOO_LONG = "TEXT_TOO_LONG"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    JOB_ALREADY_FINISHED = "JOB_ALREADY_FINISHED"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    RATE_LIMITED = "RATE_LIMITED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    GPU_UNAVAILABLE = "GPU_UNAVAILABLE"
    INFERENCE_TIMEOUT = "INFERENCE_TIMEOUT"

    @property
    def http_status(self) -> int:
        return _METADATA[self].http_status

    @property
    def title(self) -> str:
        return _METADATA[self].title


_METADATA: dict[ErrorCode, _CodeMeta] = {
    ErrorCode.INVALID_AUDIO_FORMAT: _CodeMeta(400, "Invalid audio format"),
    ErrorCode.REF_TEXT_REQUIRED: _CodeMeta(400, "Reference text is required"),
    ErrorCode.INVALID_PROFILE_FORMAT: _CodeMeta(400, "Invalid profile file format"),
    ErrorCode.TEXT_TOO_LONG: _CodeMeta(400, "Text is too long"),
    ErrorCode.UNAUTHORIZED: _CodeMeta(401, "Authentication required"),
    ErrorCode.FORBIDDEN: _CodeMeta(403, "Access to this resource is forbidden"),
    ErrorCode.NOT_FOUND: _CodeMeta(404, "Resource not found"),
    ErrorCode.JOB_ALREADY_FINISHED: _CodeMeta(409, "Job is already finished"),
    ErrorCode.PAYLOAD_TOO_LARGE: _CodeMeta(413, "Request payload is too large"),
    ErrorCode.RATE_LIMITED: _CodeMeta(429, "Rate limit exceeded"),
    ErrorCode.INTERNAL_ERROR: _CodeMeta(500, "Internal server error"),
    ErrorCode.GPU_UNAVAILABLE: _CodeMeta(503, "GPU is currently unavailable"),
    ErrorCode.INFERENCE_TIMEOUT: _CodeMeta(504, "Inference timed out"),
}

DEFAULT_TYPE_BASE_URL = "https://api.qwen3-tts.example.com/errors"


def build_problem_details(
    code: ErrorCode,
    *,
    detail: str,
    request_id: str | None,
    type_base_url: str = DEFAULT_TYPE_BASE_URL,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a Problem Details JSON dict for ``code``.

    ``request_id`` falls back to an empty string so the field is always
    present in the response, simplifying log correlation.
    """
    payload: dict[str, Any] = {
        "type": f"{type_base_url.rstrip('/')}/{code.value}",
        "title": code.title,
        "status": code.http_status,
        "code": code.value,
        "detail": detail,
        "request_id": request_id or "",
    }
    if extra:
        payload.update(extra)
    return payload


class ProblemDetailException(Exception):
    """Base application exception that carries a structured error code."""

    def __init__(
        self,
        code: ErrorCode,
        detail: str,
        *,
        extra: dict[str, Any] | None = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.extra = extra
        self.retry_after = retry_after

    @property
    def http_status(self) -> int:
        return self.code.http_status
