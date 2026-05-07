"""Integration tests for /voices/profiles* endpoints (Requirements 1.x, 2.x, 5.x)."""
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
from apps.voices.services import VoiceProfileService

# ---------------------------------------------------------------------------
# Fakes / Fixtures
# ---------------------------------------------------------------------------

@dataclass
class _FakeStorage:
    blobs: dict[tuple[str, str], bytes] = field(default_factory=dict)

    def upload(self, container: str, blob_path: str, data: bytes, **_kwargs):
        self.blobs[(container, blob_path)] = data

    def download(self, container: str, blob_path: str) -> bytes:
        return self.blobs[(container, blob_path)]

    def delete(self, container: str, blob_path: str) -> None:
        self.blobs.pop((container, blob_path), None)

    def read_sas_url(self, container: str, blob_path: str, *, minutes: int = 60) -> str:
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
def patched_service(storage, queue):
    service = VoiceProfileService(storage=storage, queue=queue)
    with patch(
        "apps.voices.views.get_voice_profile_service",
        return_value=service,
    ):
        yield service


@pytest.fixture
def owner(db: None) -> User:
    return User.objects.create_user(email="o@x.com", oid="oid-o")


@pytest.fixture
def admin(db: None) -> User:
    return User.objects.create_user(email="a@x.com", oid="oid-a", roles=["admin"])


@pytest.fixture
def stranger(db: None) -> User:
    return User.objects.create_user(email="s@x.com", oid="oid-s")


def _client_for(user: User) -> APIClient:
    pair = issue_token_pair(user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {pair.access_token}")
    return client


# ---------------------------------------------------------------------------
# POST /voices/profiles  — F-01
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestPostProfilesFromAudio:
    def test_creates_profile_and_returns_sas_plus_job_id(
        self, owner: User, patched_service, storage, queue
    ) -> None:
        client = _client_for(owner)
        response = client.post(
            "/voices/profiles",
            data={
                "ref_audio": SimpleUploadedFile(
                    "voice.wav", _wav_bytes(), content_type="audio/wav"
                ),
                "ref_text": "ref text",
                "x_vector_only": "false",
                "name": "MyVoice",
            },
            format="multipart",
        )
        assert response.status_code == 201
        body = response.json()
        assert body["sas_url"].startswith("https://stub.local/profiles/")
        assert body["job_id"]
        assert body["status_url"] == f"/jobs/{body['job_id']}"
        assert body["source"] == "generated"
        assert body["x_vector_only"] is False
        assert body["ref_text"] == "ref text"
        # Reference audio uploaded to tmp.
        tmp_uploads = [k for k in storage.blobs if k[0] == "tmp"]
        assert len(tmp_uploads) == 1
        # Job message enqueued with job_type=create_profile.
        assert queue.enqueued
        assert queue.enqueued[0]["job_type"] == "create_profile"

    def test_missing_ref_text_returns_400_problem(
        self, owner: User, patched_service
    ) -> None:
        client = _client_for(owner)
        response = client.post(
            "/voices/profiles",
            data={
                "ref_audio": SimpleUploadedFile(
                    "voice.wav", _wav_bytes(), content_type="audio/wav"
                ),
                "x_vector_only": "false",
            },
            format="multipart",
        )
        assert response.status_code == 400
        assert response.json()["code"] == "REF_TEXT_REQUIRED"

    def test_invalid_audio_format_returns_400(
        self, owner: User, patched_service
    ) -> None:
        client = _client_for(owner)
        response = client.post(
            "/voices/profiles",
            data={
                "ref_audio": SimpleUploadedFile(
                    "voice.exe", b"\x00" * 100, content_type="application/octet-stream"
                ),
                "ref_text": "ok",
            },
            format="multipart",
        )
        assert response.status_code == 400
        assert response.json()["code"] == "INVALID_AUDIO_FORMAT"

    def test_unauthenticated_request_returns_401(self) -> None:
        response = APIClient().post("/voices/profiles", data={})
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"


# ---------------------------------------------------------------------------
# POST /voices/profiles/upload  — F-02
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestPostProfilesUpload:
    def test_uploads_pt_file_and_persists_metadata(
        self, owner: User, patched_service, storage
    ) -> None:
        client = _client_for(owner)
        data = _serialize_profile()
        response = client.post(
            "/voices/profiles/upload",
            data={
                "pt_file": SimpleUploadedFile(
                    "voice.pt", data, content_type="application/octet-stream"
                ),
                "name": "Uploaded",
            },
            format="multipart",
        )
        assert response.status_code == 201
        body = response.json()
        assert body["source"] == "uploaded"
        assert body["name"] == "Uploaded"
        # Blob stored under profiles/<owner>/<id>.pt.
        keys = [k for k in storage.blobs if k[0] == "profiles"]
        assert keys

    def test_invalid_pt_returns_400(self, owner: User, patched_service) -> None:
        client = _client_for(owner)
        response = client.post(
            "/voices/profiles/upload",
            data={
                "pt_file": SimpleUploadedFile(
                    "bad.pt", b"not-a-pt", content_type="application/octet-stream"
                ),
            },
            format="multipart",
        )
        assert response.status_code == 400
        assert response.json()["code"] == "INVALID_PROFILE_FORMAT"


# ---------------------------------------------------------------------------
# GET /voices/profiles  — F-05 list
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestListProfiles:
    def test_returns_only_owners_profiles(
        self, owner: User, stranger: User, patched_service
    ) -> None:
        owner_profile = patched_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="MyOnly"
        )
        patched_service.upload_pt_file(
            owner=stranger, pt_data=_serialize_profile(), name="Theirs"
        )
        response = _client_for(owner).get("/voices/profiles")
        assert response.status_code == 200
        ids = [p["id"] for p in response.json()]
        assert ids == [owner_profile.id]


# ---------------------------------------------------------------------------
# GET /voices/profiles/{id}
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestProfileDetail:
    def test_owner_can_fetch(self, owner: User, patched_service) -> None:
        profile = patched_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        response = _client_for(owner).get(f"/voices/profiles/{profile.id}")
        assert response.status_code == 200
        assert response.json()["id"] == profile.id

    def test_other_user_returns_403(
        self, owner: User, stranger: User, patched_service
    ) -> None:
        profile = patched_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        response = _client_for(stranger).get(f"/voices/profiles/{profile.id}")
        assert response.status_code == 403
        assert response.json()["code"] == "FORBIDDEN"

    def test_admin_can_fetch_other_users_profile(
        self, owner: User, admin: User, patched_service
    ) -> None:
        profile = patched_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        response = _client_for(admin).get(f"/voices/profiles/{profile.id}")
        assert response.status_code == 200

    def test_unknown_id_returns_404(self, owner: User, patched_service) -> None:
        response = _client_for(owner).get("/voices/profiles/vp_nope")
        assert response.status_code == 404
        assert response.json()["code"] == "NOT_FOUND"


# ---------------------------------------------------------------------------
# GET /voices/profiles/{id}/download
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestProfileDownload:
    def test_owner_receives_60_minute_sas_url(
        self, owner: User, patched_service
    ) -> None:
        profile = patched_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        response = _client_for(owner).get(
            f"/voices/profiles/{profile.id}/download"
        )
        assert response.status_code == 200
        body = response.json()
        assert body["sas_url"].startswith("https://stub.local/profiles/")
        assert body["expires_in_minutes"] == 60

    def test_stranger_returns_403(
        self, owner: User, stranger: User, patched_service
    ) -> None:
        profile = patched_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        response = _client_for(stranger).get(
            f"/voices/profiles/{profile.id}/download"
        )
        assert response.status_code == 403


# ---------------------------------------------------------------------------
# DELETE /voices/profiles/{id}
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestProfileDelete:
    def test_owner_logical_delete_returns_204(
        self, owner: User, patched_service
    ) -> None:
        profile = patched_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        response = _client_for(owner).delete(f"/voices/profiles/{profile.id}")
        assert response.status_code == 204
        profile.refresh_from_db()
        assert profile.deleted_at is not None

    def test_stranger_delete_returns_403(
        self, owner: User, stranger: User, patched_service
    ) -> None:
        profile = patched_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        response = _client_for(stranger).delete(
            f"/voices/profiles/{profile.id}"
        )
        assert response.status_code == 403
        profile.refresh_from_db()
        assert profile.deleted_at is None

    def test_already_deleted_returns_404_after_delete(
        self, owner: User, patched_service
    ) -> None:
        profile = patched_service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        client = _client_for(owner)
        first = client.delete(f"/voices/profiles/{profile.id}")
        assert first.status_code == 204
        # Subsequent reads see the row as not-found (logical delete hidden).
        second = client.get(f"/voices/profiles/{profile.id}")
        assert second.status_code == 404
