"""Tests for SynthesisService (Requirements 3.x, 4.x)."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any

import pytest
import torch

from apps.accounts.models import User
from apps.common.errors import ErrorCode, ProblemDetailException
from apps.common.ids import is_job_id
from apps.jobs.models import Job
from apps.voices.services import VoiceProfileService
from apps.voices.synthesis import (
    SYNC_SYNTH_MAX_TEXT_CHARS,
    SYNTH_TEXT_MAX_CHARS,
    SynthesisService,
)

# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

@dataclass
class _FakeStorage:
    blobs: dict[tuple[str, str], bytes] = field(default_factory=dict)
    sas_urls: list[tuple[str, str, int]] = field(default_factory=list)

    def upload(self, container: str, blob_path: str, data: bytes, **_kwargs):
        self.blobs[(container, blob_path)] = data

    def delete(self, container: str, blob_path: str) -> None:
        self.blobs.pop((container, blob_path), None)

    def read_sas_url(self, container: str, blob_path: str, *, minutes: int = 60) -> str:
        self.sas_urls.append((container, blob_path, minutes))
        return f"https://stub.local/{container}/{blob_path}?sig=stub&minutes={minutes}"


@dataclass
class _FakeQueue:
    enqueued: list[dict[str, Any]] = field(default_factory=list)

    def enqueue(self, payload: dict[str, Any]) -> None:
        self.enqueued.append(payload)


def _serialize_profile() -> bytes:
    buffer = io.BytesIO()
    torch.save(
        {
            "items": [
                {
                    "ref_code": torch.zeros(1, dtype=torch.float32),
                    "ref_spk_embedding": torch.zeros(192, dtype=torch.float32),
                }
            ]
        },
        buffer,
    )
    return buffer.getvalue()


def _wav_bytes() -> bytes:
    return (
        b"RIFF" + (4096 + 36).to_bytes(4, "little") + b"WAVE" + b"\x00" * 4096
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def storage() -> _FakeStorage:
    return _FakeStorage()


@pytest.fixture
def queue() -> _FakeQueue:
    return _FakeQueue()


@pytest.fixture
def profile_service(storage, queue) -> VoiceProfileService:
    return VoiceProfileService(storage=storage, queue=queue)


@pytest.fixture
def owner(db: None) -> User:
    return User.objects.create_user(email="o@x.com", oid="oid-o")


@pytest.fixture
def stranger(db: None) -> User:
    return User.objects.create_user(email="s@x.com", oid="oid-s")


@pytest.fixture
def profile(owner, profile_service: VoiceProfileService):
    return profile_service.upload_pt_file(
        owner=owner, pt_data=_serialize_profile(), name="A"
    )


def _make_synth_service(profile_service, storage, queue, **overrides):
    defaults = {
        "profile_service": profile_service,
        "storage": storage,
        "queue": queue,
        "sync_timeout_seconds": 1.0,
        "sync_poll_interval": 0.0,
        "sleep": lambda _seconds: None,
    }
    defaults.update(overrides)
    return SynthesisService(**defaults)


# ---------------------------------------------------------------------------
# F-03 synthesize - async path
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestSynthesizeAsync:
    def test_creates_pending_job_and_enqueues(
        self, profile_service, storage, queue, owner, profile
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)
        result = svc.synthesize(
            owner=owner,
            profile_id=profile.id,
            text="hello",
            language="Japanese",
            async_mode=True,
        )
        assert is_job_id(result.job.id)
        assert result.job.status == Job.Status.PENDING
        assert result.job.type == Job.Type.SYNTHESIZE
        assert result.sas_url is None  # async mode
        msg = queue.enqueued[-1]
        assert msg["job_type"] == "synthesize"
        assert msg["profile_blob_path"] == profile.blob_path
        assert msg["text"] == "hello"
        assert msg["language"] == "Japanese"
        assert msg["output_blob_path"].startswith("outputs/")

    def test_unknown_profile_returns_404(
        self, profile_service, storage, queue, owner
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)
        with pytest.raises(ProblemDetailException) as excinfo:
            svc.synthesize(
                owner=owner,
                profile_id="vp_unknown",
                text="hi",
                async_mode=True,
            )
        assert excinfo.value.code is ErrorCode.NOT_FOUND

    def test_other_users_profile_returns_403(
        self, profile_service, storage, queue, owner, stranger, profile
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)
        with pytest.raises(ProblemDetailException) as excinfo:
            svc.synthesize(
                owner=stranger,
                profile_id=profile.id,
                text="hi",
                async_mode=True,
            )
        assert excinfo.value.code is ErrorCode.FORBIDDEN

    def test_text_too_long_rejected(
        self, profile_service, storage, queue, owner, profile
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)
        with pytest.raises(ProblemDetailException) as excinfo:
            svc.synthesize(
                owner=owner,
                profile_id=profile.id,
                text="a" * (SYNTH_TEXT_MAX_CHARS + 1),
                async_mode=True,
            )
        assert excinfo.value.code is ErrorCode.TEXT_TOO_LONG


# ---------------------------------------------------------------------------
# F-03 synthesize - sync path
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestSynthesizeSync:
    def test_returns_sas_url_when_worker_marks_job_succeeded(
        self, profile_service, storage, queue, owner, profile
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)

        # Patch the queue to immediately complete the job (simulating the
        # worker's callback writing back to the DB).
        original_enqueue = queue.enqueue

        def _enqueue_and_complete(payload):
            original_enqueue(payload)
            job = Job.objects.get(pk=payload["job_id"])
            job.status = Job.Status.SUCCEEDED
            job.result_json = {"output_blob_path": payload["output_blob_path"]}
            job.save(update_fields=["status", "result_json"])

        queue.enqueue = _enqueue_and_complete

        result = svc.synthesize(
            owner=owner,
            profile_id=profile.id,
            text="hello",
            async_mode=False,
        )
        assert result.sas_url is not None
        assert result.sas_url.startswith("https://stub.local/outputs/")
        assert result.job.status == Job.Status.SUCCEEDED

    def test_falls_back_to_async_when_text_exceeds_sync_threshold(
        self, profile_service, storage, queue, owner, profile
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)
        result = svc.synthesize(
            owner=owner,
            profile_id=profile.id,
            text="a" * (SYNC_SYNTH_MAX_TEXT_CHARS + 1),
            async_mode=False,
        )
        assert result.sas_url is None  # treated as async
        assert result.job.status == Job.Status.PENDING

    def test_timeout_raises_inference_timeout_problem(
        self, profile_service, storage, queue, owner, profile
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)
        with pytest.raises(ProblemDetailException) as excinfo:
            svc.synthesize(
                owner=owner,
                profile_id=profile.id,
                text="hi",
                async_mode=False,
            )
        assert excinfo.value.code is ErrorCode.INFERENCE_TIMEOUT

    def test_failed_job_propagates_error_code(
        self, profile_service, storage, queue, owner, profile
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)
        original_enqueue = queue.enqueue

        def _enqueue_and_fail(payload):
            original_enqueue(payload)
            job = Job.objects.get(pk=payload["job_id"])
            job.status = Job.Status.FAILED
            job.error_json = {
                "code": "INFERENCE_TIMEOUT",
                "detail": "exceeded budget",
            }
            job.save(update_fields=["status", "error_json"])

        queue.enqueue = _enqueue_and_fail
        with pytest.raises(ProblemDetailException) as excinfo:
            svc.synthesize(
                owner=owner,
                profile_id=profile.id,
                text="hi",
                async_mode=False,
            )
        assert excinfo.value.code is ErrorCode.INFERENCE_TIMEOUT
        assert "exceeded budget" in excinfo.value.detail


# ---------------------------------------------------------------------------
# F-04 clone
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestClone:
    def test_creates_clone_job_and_enqueues_with_tmp_audio(
        self, profile_service, storage, queue, owner
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)
        result = svc.clone(
            owner=owner,
            ref_audio=_wav_bytes(),
            ref_audio_filename="r.wav",
            ref_text="ref text",
            text="hello",
            x_vector_only=False,
            async_mode=True,
        )
        assert result.job.type == Job.Type.CLONE
        assert result.profile is None  # clone does not produce a profile row
        # Reference audio uploaded to tmp.
        tmp_uploads = [k for k in storage.blobs if k[0] == "tmp"]
        assert len(tmp_uploads) == 1
        # Job message references the staged tmp blob.
        msg = queue.enqueued[-1]
        assert msg["job_type"] == "clone"
        assert msg["ref_audio_blob_path"] == f"tmp/{tmp_uploads[0][1]}"
        assert msg["ref_text"] == "ref text"

    def test_x_vector_only_skips_ref_text(
        self, profile_service, storage, queue, owner
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)
        result = svc.clone(
            owner=owner,
            ref_audio=_wav_bytes(),
            ref_audio_filename="r.wav",
            ref_text=None,
            text="hi",
            x_vector_only=True,
            async_mode=True,
        )
        assert result.job is not None

    def test_missing_ref_text_with_default_mode_returns_problem(
        self, profile_service, storage, queue, owner
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)
        with pytest.raises(ProblemDetailException) as excinfo:
            svc.clone(
                owner=owner,
                ref_audio=_wav_bytes(),
                ref_audio_filename="r.wav",
                ref_text=None,
                text="hi",
                x_vector_only=False,
                async_mode=True,
            )
        assert excinfo.value.code is ErrorCode.REF_TEXT_REQUIRED

    def test_invalid_audio_format_rejected(
        self, profile_service, storage, queue, owner
    ) -> None:
        svc = _make_synth_service(profile_service, storage, queue)
        with pytest.raises(ProblemDetailException) as excinfo:
            svc.clone(
                owner=owner,
                ref_audio=b"PK\x03\x04",
                ref_audio_filename="r.wav",
                ref_text="ok",
                text="hi",
                x_vector_only=False,
                async_mode=True,
            )
        assert excinfo.value.code is ErrorCode.INVALID_AUDIO_FORMAT
