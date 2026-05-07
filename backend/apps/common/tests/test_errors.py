"""Tests for the RFC 7807 error catalogue (Requirements 8.7)."""
from __future__ import annotations

import pytest

from apps.common.errors import ErrorCode, build_problem_details


class TestErrorCodeCatalogue:
    @pytest.mark.parametrize(
        ("code", "expected_status"),
        [
            (ErrorCode.INVALID_AUDIO_FORMAT, 400),
            (ErrorCode.REF_TEXT_REQUIRED, 400),
            (ErrorCode.INVALID_PROFILE_FORMAT, 400),
            (ErrorCode.TEXT_TOO_LONG, 400),
            (ErrorCode.UNAUTHORIZED, 401),
            (ErrorCode.FORBIDDEN, 403),
            (ErrorCode.NOT_FOUND, 404),
            (ErrorCode.JOB_ALREADY_FINISHED, 409),
            (ErrorCode.PAYLOAD_TOO_LARGE, 413),
            (ErrorCode.RATE_LIMITED, 429),
            (ErrorCode.INTERNAL_ERROR, 500),
            (ErrorCode.GPU_UNAVAILABLE, 503),
            (ErrorCode.INFERENCE_TIMEOUT, 504),
        ],
    )
    def test_design_table_status_mapping(self, code: ErrorCode, expected_status: int) -> None:
        assert code.http_status == expected_status

    def test_each_code_has_unique_string_value(self) -> None:
        values = [c.value for c in ErrorCode]
        assert len(values) == len(set(values))


class TestBuildProblemDetails:
    def test_required_fields_present(self) -> None:
        problem = build_problem_details(
            ErrorCode.REF_TEXT_REQUIRED,
            detail="ref_text is required when x_vector_only=false",
            request_id="rid-1",
        )
        assert problem == {
            "type": "https://api.qwen3-tts.example.com/errors/REF_TEXT_REQUIRED",
            "title": "Reference text is required",
            "status": 400,
            "code": "REF_TEXT_REQUIRED",
            "detail": "ref_text is required when x_vector_only=false",
            "request_id": "rid-1",
        }

    def test_request_id_omitted_when_unknown(self) -> None:
        problem = build_problem_details(
            ErrorCode.NOT_FOUND,
            detail="profile not found",
            request_id=None,
        )
        assert problem["request_id"] == ""

    def test_custom_type_base_url_respected(self) -> None:
        problem = build_problem_details(
            ErrorCode.NOT_FOUND,
            detail="profile not found",
            request_id="rid",
            type_base_url="https://example.test/errors",
        )
        assert problem["type"] == "https://example.test/errors/NOT_FOUND"
