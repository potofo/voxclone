"""Integration tests for /voices/synthesize and /voices/clone (Requirements 3.x, 4.x)."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import patch

import pytest
import torch
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import clear_url_caches
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tokens import issue_token_pair
from apps.jobs.models import Job
from apps.voices.services import VoiceProfileService
from apps.voices.synthesis import SynthesisService


@dataclass
class _FakeStorage:
    blobs: dict[tuple[str, str], bytes] = field(default_factory=dict)

    def upload(self, container: str, blob_path: str, data: bytes, **_kwargs):
        self.blobs[(container, blob_path)] = data

    def delete(self, container: str, blob_path: str) -> None:
        self.blobs.pop((container, blob_path), None)

    def read_sas_url(self, container: str, blob_path: str, *, minutes: int = 60) -> str:
        return f"https://stub.local/{container}/{blob_path}?sig=stub&minutes={minutes}"


@dataclass
class _FakeQueue:
    enqueued: list[dict[str, Any]] = field(default_factory=list)
    auto_succeed: bool = False
    output_blob_paths: dict[str, str] = field(default_factory=dict)

    def enqueue(self, payload: dict[str, Any]) -> None:
        self.enqueued.append(payload)
        if self.auto_succeed:
            job = Job.objects.get(pk=payload["job_id"])
            job.status = Job.Status.SUCCEEDED
            job.result_json = {"output_blob_path": payload["output_blob_path"]}
            job.save(update_fields=["status", "result_json"])
            self.output_blob_paths[payload["job_id"]] = payload[
                "output_blob_path"
            ]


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
    return b"RIFF" + (4096 + 36).to_bytes(4, "little") + b"WAVE" + b"\x00" * 4096


@pytest.fixture(autouse=True)
def _refresh_urls():
    clear_url_caches()
    yield
    clear_url_caches()


@pytest.fixture
def storage() -> _FakeStorage:
    return _FakeStorage()


@pytest.fixture
def queue() -> _FakeQueue:
    return _FakeQueue()


@pytest.fixture
def patched_services(storage, queue):
    profile_service = VoiceProfileService(storage=storage, queue=queue)
    synth_service = SynthesisService(
        profile_service=profile_service,
        storage=storage,
        queue=queue,
        sync_timeout_seconds=1.0,
        sync_poll_interval=0.0,
        sleep=lambda _s: None,
    )
    with patch(
        "apps.voices.views.get_voice_profile_service",
        return_value=profile_service,
    ), patch(
        "apps.voices.views.get_synthesis_service",
        return_value=synth_service,
    ):
        yield profile_service, synth_service


@pytest.fixture
def owner(db: None) -> User:
    return User.objects.create_user(email="o@x.com", oid="oid-o")


@pytest.fixture
def stranger(db: None) -> User:
    return User.objects.create_user(email="s@x.com", oid="oid-s")


def _client_for(user: User) -> APIClient:
    pair = issue_token_pair(user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {pair.access_token}")
    return client


# ---------------------------------------------------------------------------
# /voices/synthesize - F-03
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestSynthesizeView:
    def test_async_returns_202_with_job_id(
        self, owner: User, patched_services
    ) -> None:
        profile_service, _synth_service = patched_services
        profile = profile_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        response = _client_for(owner).post(
            "/voices/synthesize",
            data={
                "profile_id": profile.id,
                "text": "hello",
                "language": "Japanese",
                "async_mode": "true",
            },
        )
        assert response.status_code == 202
        body = response.json()
        assert body["job_id"]
        assert body["stream_url"] == f"/jobs/{body['job_id']}/stream"
        assert body["status_url"] == f"/jobs/{body['job_id']}"
        assert "sas_url" not in body

    def test_sync_returns_200_with_sas_when_worker_succeeds(
        self, owner: User, patched_services, queue: _FakeQueue
    ) -> None:
        profile_service, _ = patched_services
        profile = profile_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        queue.auto_succeed = True
        response = _client_for(owner).post(
            "/voices/synthesize",
            data={
                "profile_id": profile.id,
                "text": "hi",
                "async_mode": "false",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["sas_url"].startswith("https://stub.local/outputs/")
        assert body["expires_in_minutes"] == 60

    def test_text_too_long_returns_400(
        self, owner: User, patched_services
    ) -> None:
        profile_service, _ = patched_services
        profile = profile_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        response = _client_for(owner).post(
            "/voices/synthesize",
            data={
                "profile_id": profile.id,
                "text": "a" * 2_001,
                "async_mode": "true",
            },
        )
        assert response.status_code == 400
        # Either DRF max_length validation or service-level TEXT_TOO_LONG.
        assert response.json()["code"] in {"TEXT_TOO_LONG", "REF_TEXT_REQUIRED"}

    def test_unknown_profile_returns_404(
        self, owner: User, patched_services
    ) -> None:
        response = _client_for(owner).post(
            "/voices/synthesize",
            data={
                "profile_id": "vp_unknown",
                "text": "hi",
                "async_mode": "true",
            },
        )
        assert response.status_code == 404
        assert response.json()["code"] == "NOT_FOUND"

    def test_other_users_profile_returns_403(
        self, owner: User, stranger: User, patched_services
    ) -> None:
        profile_service, _ = patched_services
        profile = profile_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        response = _client_for(stranger).post(
            "/voices/synthesize",
            data={
                "profile_id": profile.id,
                "text": "hi",
                "async_mode": "true",
            },
        )
        assert response.status_code == 403
        assert response.json()["code"] == "FORBIDDEN"

    def test_unauthenticated_returns_401(self) -> None:
        response = APIClient().post("/voices/synthesize", data={})
        assert response.status_code == 401


# ---------------------------------------------------------------------------
# /voices/clone - F-04
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCloneView:
    def test_async_returns_202_with_job_id(
        self, owner: User, patched_services
    ) -> None:
        response = _client_for(owner).post(
            "/voices/clone",
            data={
                "ref_audio": SimpleUploadedFile(
                    "r.wav", _wav_bytes(), content_type="audio/wav"
                ),
                "ref_text": "ok",
                "text": "hi",
                "async_mode": "true",
            },
            format="multipart",
        )
        assert response.status_code == 202
        body = response.json()
        assert body["job_id"]
        assert body["stream_url"]

    def test_missing_ref_text_returns_400(
        self, owner: User, patched_services
    ) -> None:
        response = _client_for(owner).post(
            "/voices/clone",
            data={
                "ref_audio": SimpleUploadedFile(
                    "r.wav", _wav_bytes(), content_type="audio/wav"
                ),
                "text": "hi",
                "x_vector_only": "false",
                "async_mode": "true",
            },
            format="multipart",
        )
        assert response.status_code == 400
        assert response.json()["code"] == "REF_TEXT_REQUIRED"

    def test_invalid_audio_format_returns_400(
        self, owner: User, patched_services
    ) -> None:
        response = _client_for(owner).post(
            "/voices/clone",
            data={
                "ref_audio": SimpleUploadedFile(
                    "r.exe", b"\x00" * 100, content_type="application/octet-stream"
                ),
                "ref_text": "ok",
                "text": "hi",
                "async_mode": "true",
            },
            format="multipart",
        )
        assert response.status_code == 400
        assert response.json()["code"] == "INVALID_AUDIO_FORMAT"
