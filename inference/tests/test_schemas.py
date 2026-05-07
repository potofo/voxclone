"""Tests for Pydantic job-message schemas."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import JobMessage, StatusUpdate


class TestJobMessage:
    def test_create_profile_requires_ref_audio_blob_path(self) -> None:
        with pytest.raises(ValidationError, match="ref_audio_blob_path"):
            JobMessage(
                job_id="job_1",
                job_type="create_profile",
                owner_id="u",
                request_id="rid",
                output_blob_path="profiles/u/x.pt",
            )

    def test_synthesize_requires_profile_blob_path_and_text(self) -> None:
        with pytest.raises(ValidationError):
            JobMessage(
                job_id="job_1",
                job_type="synthesize",
                owner_id="u",
                request_id="rid",
                profile_blob_path="profiles/u/x.pt",
                output_blob_path="outputs/u/job_1.wav",
            )

    def test_clone_requires_ref_audio_and_text(self) -> None:
        with pytest.raises(ValidationError):
            JobMessage(
                job_id="job_1",
                job_type="clone",
                owner_id="u",
                request_id="rid",
                ref_audio_blob_path="tmp/u/r.wav",
                output_blob_path="outputs/u/job_1.wav",
            )

    def test_valid_synthesize_message_round_trips(self) -> None:
        m = JobMessage(
            job_id="job_1",
            job_type="synthesize",
            owner_id="u",
            request_id="rid",
            profile_blob_path="profiles/u/x.pt",
            text="こんにちは",
            language="Japanese",
            output_blob_path="outputs/u/job_1.wav",
        )
        assert m.language == "Japanese"
        assert m.model_dump()["text"] == "こんにちは"

    def test_default_language_is_auto(self) -> None:
        m = JobMessage(
            job_id="job_1",
            job_type="synthesize",
            owner_id="u",
            request_id="rid",
            profile_blob_path="profiles/u/x.pt",
            text="hi",
            output_blob_path="outputs/u/job_1.wav",
        )
        assert m.language == "Auto"


class TestStatusUpdate:
    def test_progress_must_be_between_0_and_1(self) -> None:
        with pytest.raises(ValidationError):
            StatusUpdate(job_id="job_1", status="running", progress=2.0)

    def test_succeeded_payload(self) -> None:
        update = StatusUpdate(
            job_id="job_1",
            status="succeeded",
            output_blob_path="outputs/u/job_1.wav",
            request_id="rid",
        )
        assert update.error_code is None
        assert update.output_blob_path == "outputs/u/job_1.wav"
