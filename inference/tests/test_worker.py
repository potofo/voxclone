"""Tests for the worker dispatcher (Requirements 1.6, 3.7, 4.2, 6.7)."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest
import soundfile as sf

from app.schemas import JobMessage
from app.storage import InferenceStorageError
from app.worker import (
    InferenceTimeoutError,
    JobDispatcher,
)

# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

@dataclass
class _FakeStorage:
    """In-memory blob storage stub with download/upload/delete tracking."""

    blobs: dict[tuple[str, str], bytes] = field(default_factory=dict)
    upload_log: list[tuple[str, str, bytes]] = field(default_factory=list)
    delete_log: list[tuple[str, str]] = field(default_factory=list)

    def download_to_file(self, container: str, blob_path: str, destination):
        key = (container, blob_path)
        if key not in self.blobs:
            raise InferenceStorageError(f"missing {container}/{blob_path}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(self.blobs[key])

    def upload_from_file(self, container: str, blob_path: str, source):
        data = source.read_bytes()
        self.upload_log.append((container, blob_path, data))
        self.blobs[(container, blob_path)] = data

    def upload_bytes(self, container: str, blob_path: str, data: bytes):
        self.upload_log.append((container, blob_path, data))
        self.blobs[(container, blob_path)] = data

    def safe_delete(self, container: str, blob_path: str) -> None:
        self.delete_log.append((container, blob_path))
        self.blobs.pop((container, blob_path), None)


class _FakeStatusCallback:
    def __init__(self) -> None:
        self.updates: list[dict[str, Any]] = []

    def __call__(self, payload: dict[str, Any]) -> None:
        self.updates.append(payload)


@dataclass
class _FakeTts:
    create_calls: list[dict[str, Any]] = field(default_factory=list)
    generate_calls: list[dict[str, Any]] = field(default_factory=list)
    create_side_effect: Exception | None = None
    generate_side_effect: Exception | None = None

    def create_voice_clone_prompt(self, **kwargs):
        if self.create_side_effect is not None:
            raise self.create_side_effect
        self.create_calls.append(kwargs)
        return {
            "items": [
                {
                    "ref_code": [0.0],
                    "ref_spk_embedding": [0.1] * 192,
                }
            ]
        }

    def generate_voice_clone(self, **kwargs):
        if self.generate_side_effect is not None:
            raise self.generate_side_effect
        self.generate_calls.append(kwargs)
        # Tiny synthesised WAV.
        buffer = io.BytesIO()
        sf.write(buffer, np.zeros(800, dtype=np.float32), 16_000, format="WAV")
        return buffer.getvalue()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def storage() -> _FakeStorage:
    return _FakeStorage()


@pytest.fixture
def callback() -> _FakeStatusCallback:
    return _FakeStatusCallback()


@pytest.fixture
def tts() -> _FakeTts:
    return _FakeTts()


@pytest.fixture
def dispatcher(storage, callback, tts) -> JobDispatcher:
    return JobDispatcher(
        tts=tts,
        storage=storage,
        status_callback=callback,
        inference_timeout_seconds=5,
        # No retries in tests so timeouts surface immediately.
    )


def _wav_bytes() -> bytes:
    buffer = io.BytesIO()
    sf.write(buffer, np.zeros(1600, dtype=np.float32), 16_000, format="WAV")
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Status callback flow
# ---------------------------------------------------------------------------

class TestStatusCallbackFlow:
    def test_sends_running_then_succeeded_on_success(
        self,
        dispatcher: JobDispatcher,
        storage: _FakeStorage,
        callback: _FakeStatusCallback,
    ) -> None:
        storage.blobs[("tmp", "u/r.wav")] = _wav_bytes()
        msg = JobMessage(
            job_id="job_1",
            job_type="clone",
            owner_id="u",
            request_id="rid",
            ref_audio_blob_path="tmp/u/r.wav",
            text="hello",
            output_blob_path="outputs/u/job_1.wav",
        )
        dispatcher.dispatch(msg)
        statuses = [u["status"] for u in callback.updates]
        assert statuses == ["running", "succeeded"]
        assert callback.updates[-1]["output_blob_path"] == "outputs/u/job_1.wav"
        assert callback.updates[-1]["request_id"] == "rid"

    def test_sends_running_then_failed_on_unexpected_exception(
        self,
        storage: _FakeStorage,
        callback: _FakeStatusCallback,
        tts: _FakeTts,
    ) -> None:
        storage.blobs[("tmp", "u/r.wav")] = _wav_bytes()
        tts.generate_side_effect = RuntimeError("model crashed")
        dispatcher = JobDispatcher(
            tts=tts,
            storage=storage,
            status_callback=callback,
            inference_timeout_seconds=5,
        )
        msg = JobMessage(
            job_id="job_1",
            job_type="clone",
            owner_id="u",
            request_id="rid",
            ref_audio_blob_path="tmp/u/r.wav",
            text="hello",
            output_blob_path="outputs/u/job_1.wav",
        )
        dispatcher.dispatch(msg)
        statuses = [u["status"] for u in callback.updates]
        assert statuses == ["running", "failed"]
        last = callback.updates[-1]
        assert last["error_code"] == "INTERNAL_ERROR"
        assert "model crashed" in last["error_detail"]

    def test_inference_timeout_maps_to_INFERENCE_TIMEOUT_status(
        self,
        storage: _FakeStorage,
        callback: _FakeStatusCallback,
        tts: _FakeTts,
    ) -> None:
        storage.blobs[("tmp", "u/r.wav")] = _wav_bytes()
        tts.generate_side_effect = InferenceTimeoutError("exceeded budget")
        dispatcher = JobDispatcher(
            tts=tts,
            storage=storage,
            status_callback=callback,
            inference_timeout_seconds=5,
        )
        msg = JobMessage(
            job_id="job_1",
            job_type="clone",
            owner_id="u",
            request_id="rid",
            ref_audio_blob_path="tmp/u/r.wav",
            text="hello",
            output_blob_path="outputs/u/job_1.wav",
        )
        dispatcher.dispatch(msg)
        last = callback.updates[-1]
        assert last["status"] == "failed"
        assert last["error_code"] == "INFERENCE_TIMEOUT"


# ---------------------------------------------------------------------------
# Per-job-type behaviour
# ---------------------------------------------------------------------------

class TestCreateProfileHandler:
    def test_uploads_pt_profile_to_outputs_path(
        self,
        dispatcher: JobDispatcher,
        storage: _FakeStorage,
        tts: _FakeTts,
    ) -> None:
        storage.blobs[("tmp", "u/r.wav")] = _wav_bytes()
        msg = JobMessage(
            job_id="job_1",
            job_type="create_profile",
            owner_id="u",
            request_id="rid",
            ref_audio_blob_path="tmp/u/r.wav",
            ref_text="ref text",
            output_blob_path="profiles/u/vp_1.pt",
        )
        dispatcher.dispatch(msg)
        # Profile blob was uploaded under the expected (container, key) pair.
        uploaded = [u for u in storage.upload_log if u[0] == "profiles"]
        assert uploaded
        container, blob_key, _payload = uploaded[0]
        assert container == "profiles"
        assert blob_key == "u/vp_1.pt"  # output_blob_path minus container
        assert tts.create_calls[-1]["ref_text"] == "ref text"


def _serialize_voice_profile() -> bytes:
    """Real torch-saved voice profile so the synth handler can deserialize it."""
    import torch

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


class TestSynthesizeHandler:
    def test_downloads_profile_and_uploads_wav(
        self,
        dispatcher: JobDispatcher,
        storage: _FakeStorage,
        tts: _FakeTts,
    ) -> None:
        storage.blobs[("profiles", "u/vp_1.pt")] = _serialize_voice_profile()
        msg = JobMessage(
            job_id="job_1",
            job_type="synthesize",
            owner_id="u",
            request_id="rid",
            profile_blob_path="profiles/u/vp_1.pt",
            text="hello",
            language="Japanese",
            output_blob_path="outputs/u/job_1.wav",
        )
        dispatcher.dispatch(msg)
        uploaded = [u for u in storage.upload_log if u[0] == "outputs"]
        assert uploaded
        assert uploaded[0][1] == "u/job_1.wav"
        assert tts.generate_calls[-1]["language"] == "Japanese"


class TestCloneHandler:
    def test_cleans_up_tmp_audio_on_success(
        self,
        dispatcher: JobDispatcher,
        storage: _FakeStorage,
    ) -> None:
        storage.blobs[("tmp", "u/r.wav")] = _wav_bytes()
        msg = JobMessage(
            job_id="job_1",
            job_type="clone",
            owner_id="u",
            request_id="rid",
            ref_audio_blob_path="tmp/u/r.wav",
            text="hello",
            output_blob_path="outputs/u/job_1.wav",
        )
        dispatcher.dispatch(msg)
        # tmp reference audio deleted after processing (Requirement 4.3).
        assert ("tmp", "u/r.wav") in storage.delete_log

    def test_cleans_up_tmp_even_when_inference_fails(
        self,
        storage: _FakeStorage,
        tts: _FakeTts,
        callback: _FakeStatusCallback,
    ) -> None:
        storage.blobs[("tmp", "u/r.wav")] = _wav_bytes()
        tts.generate_side_effect = RuntimeError("boom")
        dispatcher = JobDispatcher(
            tts=tts,
            storage=storage,
            status_callback=callback,
            inference_timeout_seconds=5,
        )
        msg = JobMessage(
            job_id="job_1",
            job_type="clone",
            owner_id="u",
            request_id="rid",
            ref_audio_blob_path="tmp/u/r.wav",
            text="hello",
            output_blob_path="outputs/u/job_1.wav",
        )
        dispatcher.dispatch(msg)
        assert ("tmp", "u/r.wav") in storage.delete_log


# ---------------------------------------------------------------------------
# Cancelled jobs
# ---------------------------------------------------------------------------

class TestCancelledShortCircuit:
    def test_returns_early_when_pre_dispatch_check_reports_cancelled(
        self,
        storage: _FakeStorage,
        callback: _FakeStatusCallback,
        tts: _FakeTts,
    ) -> None:
        cancelled = MagicMock(return_value=True)
        dispatcher = JobDispatcher(
            tts=tts,
            storage=storage,
            status_callback=callback,
            inference_timeout_seconds=5,
            is_cancelled=cancelled,
        )
        msg = JobMessage(
            job_id="job_1",
            job_type="clone",
            owner_id="u",
            request_id="rid",
            ref_audio_blob_path="tmp/u/r.wav",
            text="hello",
            output_blob_path="outputs/u/job_1.wav",
        )
        dispatcher.dispatch(msg)
        # No callbacks; no work done; nothing uploaded.
        assert callback.updates == []
        assert tts.generate_calls == []
        cancelled.assert_called_with("job_1")
