"""Tests for VoiceProfileService (Requirements 1.x, 2.x, 5.x)."""
from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field
from typing import Any

import pytest
import torch
from django.utils import timezone

from apps.accounts.models import User
from apps.common.errors import ErrorCode, ProblemDetailException
from apps.common.ids import is_job_id, is_profile_id
from apps.jobs.models import Job
from apps.voices.models import VoiceProfile
from apps.voices.services import (
    PROFILES_CONTAINER,
    TMP_CONTAINER,
    VoiceProfileService,
)

# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

@dataclass
class _FakeStorage:
    blobs: dict[tuple[str, str], bytes] = field(default_factory=dict)
    sas_urls: dict[tuple[str, str], str] = field(default_factory=dict)
    delete_log: list[tuple[str, str]] = field(default_factory=list)

    def upload(self, container: str, blob_path: str, data: bytes, **_kwargs) -> None:
        self.blobs[(container, blob_path)] = data

    def download(self, container: str, blob_path: str) -> bytes:
        return self.blobs[(container, blob_path)]

    def delete(self, container: str, blob_path: str) -> None:
        self.delete_log.append((container, blob_path))
        self.blobs.pop((container, blob_path), None)

    def read_sas_url(self, container: str, blob_path: str, *, minutes: int = 60) -> str:
        url = (
            f"https://stub.blob.local/{container}/{blob_path}"
            f"?sig=stub&minutes={minutes}"
        )
        self.sas_urls[(container, blob_path)] = url
        return url


@dataclass
class _FakeQueue:
    enqueued: list[dict[str, Any]] = field(default_factory=list)

    def enqueue(self, payload: dict[str, Any]) -> None:
        self.enqueued.append(payload)


def _serialize_profile(*, x_vector_only: bool = False, ref_text: str | None = None) -> bytes:
    buffer = io.BytesIO()
    torch.save(
        {
            "items": [
                {
                    "ref_code": torch.zeros(1, dtype=torch.float32),
                    "ref_spk_embedding": torch.zeros(192, dtype=torch.float32),
                    "x_vector_only_mode": x_vector_only,
                    "icl_mode": not x_vector_only,
                    "ref_text": ref_text,
                }
            ]
        },
        buffer,
    )
    return buffer.getvalue()


def _wav_payload() -> bytes:
    # Minimal RIFF/WAVE container; audio validator only checks magic bytes.
    payload = b"RIFF" + (4096 + 36).to_bytes(4, "little") + b"WAVE" + b"\x00" * 4096
    return payload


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
def service(storage, queue) -> VoiceProfileService:
    return VoiceProfileService(storage=storage, queue=queue)


@pytest.fixture
def owner(db: None) -> User:
    return User.objects.create_user(email="o@x.com", oid="oid-o")


@pytest.fixture
def admin(db: None) -> User:
    return User.objects.create_user(email="a@x.com", oid="oid-a", roles=["admin"])


@pytest.fixture
def stranger(db: None) -> User:
    return User.objects.create_user(email="s@x.com", oid="oid-s")


# ---------------------------------------------------------------------------
# upload_pt_file (F-02)
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestUploadPtFile:
    def test_creates_profile_row_with_metadata(
        self, service: VoiceProfileService, storage: _FakeStorage, owner: User
    ) -> None:
        data = _serialize_profile(ref_text="ref text", x_vector_only=False)
        profile = service.upload_pt_file(
            owner=owner, pt_data=data, name="My Voice"
        )
        assert is_profile_id(profile.id)
        assert profile.name == "My Voice"
        assert profile.source == VoiceProfile.Source.UPLOADED
        assert profile.size_bytes == len(data)
        assert profile.sha256 == hashlib.sha256(data).hexdigest()
        # Blob persisted under profiles/<owner>/<id>.pt.
        expected_key = f"{owner.id}/{profile.id}.pt"
        assert storage.blobs[(PROFILES_CONTAINER, expected_key)] == data
        assert profile.blob_path == f"{PROFILES_CONTAINER}/{expected_key}"

    def test_rejects_invalid_pt_with_problem_detail(
        self, service: VoiceProfileService, owner: User
    ) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            service.upload_pt_file(owner=owner, pt_data=b"not-a-pt", name=None)
        assert excinfo.value.code is ErrorCode.INVALID_PROFILE_FORMAT

    def test_oversized_pt_rejected(
        self, service: VoiceProfileService, owner: User
    ) -> None:
        big = b"\x00" * (50 * 1024 * 1024 + 1)
        with pytest.raises(ProblemDetailException) as excinfo:
            service.upload_pt_file(owner=owner, pt_data=big, name=None)
        assert excinfo.value.code is ErrorCode.PAYLOAD_TOO_LARGE


# ---------------------------------------------------------------------------
# list_for_owner / get_for_owner (F-05 list + detail)
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestListForOwner:
    def test_returns_only_active_profiles_for_caller(
        self,
        service: VoiceProfileService,
        owner: User,
        stranger: User,
    ) -> None:
        active = service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        deleted = service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="B"
        )
        deleted.deleted_at = timezone.now()
        deleted.save(update_fields=["deleted_at"])
        # Profile owned by another user must not appear in the listing.
        service.upload_pt_file(
            owner=stranger, pt_data=_serialize_profile(), name="C"
        )

        profiles = list(service.list_for_owner(owner))
        ids = [p.id for p in profiles]
        assert active.id in ids
        assert deleted.id not in ids
        assert len(profiles) == 1


@pytest.mark.django_db
class TestGetForOwner:
    def test_owner_can_fetch_their_profile(
        self, service: VoiceProfileService, owner: User
    ) -> None:
        created = service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        fetched = service.get_for_owner(profile_id=created.id, user=owner)
        assert fetched.id == created.id

    def test_unknown_id_raises_not_found(
        self, service: VoiceProfileService, owner: User
    ) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            service.get_for_owner(profile_id="vp_does_not_exist", user=owner)
        assert excinfo.value.code is ErrorCode.NOT_FOUND

    def test_other_users_profile_returns_forbidden(
        self,
        service: VoiceProfileService,
        owner: User,
        stranger: User,
    ) -> None:
        created = service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        with pytest.raises(ProblemDetailException) as excinfo:
            service.get_for_owner(profile_id=created.id, user=stranger)
        assert excinfo.value.code is ErrorCode.FORBIDDEN

    def test_admin_can_access_other_users_profile(
        self,
        service: VoiceProfileService,
        owner: User,
        admin: User,
    ) -> None:
        created = service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        fetched = service.get_for_owner(profile_id=created.id, user=admin)
        assert fetched.id == created.id

    def test_logically_deleted_profile_not_visible(
        self, service: VoiceProfileService, owner: User
    ) -> None:
        created = service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        created.deleted_at = timezone.now()
        created.save(update_fields=["deleted_at"])
        with pytest.raises(ProblemDetailException) as excinfo:
            service.get_for_owner(profile_id=created.id, user=owner)
        assert excinfo.value.code is ErrorCode.NOT_FOUND


# ---------------------------------------------------------------------------
# generate_sas_url
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestGenerateSasUrl:
    def test_returns_60_minute_read_url(
        self,
        service: VoiceProfileService,
        storage: _FakeStorage,
        owner: User,
    ) -> None:
        created = service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        url = service.generate_sas_url(created)
        assert url.startswith("https://stub.blob.local/profiles/")
        assert "minutes=60" in url


# ---------------------------------------------------------------------------
# logical_delete (F-05 delete)
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestLogicalDelete:
    def test_owner_marks_deleted_at(
        self, service: VoiceProfileService, owner: User
    ) -> None:
        created = service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        before = timezone.now()
        service.logical_delete(profile_id=created.id, user=owner)
        created.refresh_from_db()
        assert created.deleted_at is not None
        assert created.deleted_at >= before

    def test_other_users_delete_returns_forbidden(
        self,
        service: VoiceProfileService,
        owner: User,
        stranger: User,
    ) -> None:
        created = service.upload_pt_file(
            owner=owner, pt_data=_serialize_profile(), name="A"
        )
        with pytest.raises(ProblemDetailException) as excinfo:
            service.logical_delete(profile_id=created.id, user=stranger)
        assert excinfo.value.code is ErrorCode.FORBIDDEN
        # Row not modified.
        created.refresh_from_db()
        assert created.deleted_at is None

    def test_unknown_id_returns_not_found(
        self, service: VoiceProfileService, owner: User
    ) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            service.logical_delete(profile_id="vp_unknown", user=owner)
        assert excinfo.value.code is ErrorCode.NOT_FOUND


# ---------------------------------------------------------------------------
# create_from_audio (F-01)
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCreateFromAudio:
    def test_creates_profile_placeholder_job_and_enqueues(
        self,
        service: VoiceProfileService,
        storage: _FakeStorage,
        queue: _FakeQueue,
        owner: User,
    ) -> None:
        wav = _wav_payload()
        profile, job = service.create_from_audio(
            owner=owner,
            ref_audio=wav,
            ref_audio_filename="voice.wav",
            ref_text="ref text",
            x_vector_only=False,
            name="My Voice",
        )
        # Profile placeholder row registered with metadata.
        assert is_profile_id(profile.id)
        assert profile.source == VoiceProfile.Source.GENERATED
        assert profile.ref_text == "ref text"
        assert profile.x_vector_only is False
        assert profile.name == "My Voice"
        assert profile.blob_path == f"{PROFILES_CONTAINER}/{owner.id}/{profile.id}.pt"

        # Reference audio uploaded to tmp container.
        tmp_uploads = [k for k in storage.blobs if k[0] == TMP_CONTAINER]
        assert len(tmp_uploads) == 1

        # Job created and enqueued.
        assert is_job_id(job.id)
        assert job.type == Job.Type.CREATE_PROFILE
        assert job.status == Job.Status.PENDING
        assert len(queue.enqueued) == 1
        message = queue.enqueued[0]
        assert message["job_id"] == job.id
        assert message["job_type"] == "create_profile"
        assert message["owner_id"] == str(owner.id)
        assert message["output_blob_path"] == profile.blob_path
        assert message["ref_text"] == "ref text"

    def test_x_vector_only_skips_ref_text_requirement(
        self, service: VoiceProfileService, owner: User
    ) -> None:
        wav = _wav_payload()
        profile, _job = service.create_from_audio(
            owner=owner,
            ref_audio=wav,
            ref_audio_filename="voice.wav",
            ref_text=None,
            x_vector_only=True,
            name=None,
        )
        assert profile.x_vector_only

    def test_missing_ref_text_with_default_mode_returns_problem(
        self, service: VoiceProfileService, owner: User
    ) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            service.create_from_audio(
                owner=owner,
                ref_audio=_wav_payload(),
                ref_audio_filename="voice.wav",
                ref_text=None,
                x_vector_only=False,
                name=None,
            )
        assert excinfo.value.code is ErrorCode.REF_TEXT_REQUIRED

    def test_invalid_audio_format_returns_problem(
        self, service: VoiceProfileService, owner: User
    ) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            service.create_from_audio(
                owner=owner,
                ref_audio=b"PK\x03\x04not-a-wav",
                ref_audio_filename="voice.wav",
                ref_text="ref",
                x_vector_only=False,
                name=None,
            )
        assert excinfo.value.code is ErrorCode.INVALID_AUDIO_FORMAT
