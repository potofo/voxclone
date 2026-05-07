"""Voice-profile service layer (Requirements 1.1-1.8, 2.1-2.5, 5.1-5.7).

The service is the single owner of business rules for profile creation,
uploading, listing, and (logical) deletion. Views and views' tests are thin
wrappers over this object so the same logic is reachable from DRF, future
GraphQL, and management commands without duplication.

Storage and queue dependencies are injected so unit tests can substitute
in-memory fakes (see ``apps/voices/tests/test_services.py``).
"""
from __future__ import annotations

import uuid
from typing import Any, Protocol

from django.db.models import QuerySet
from django.utils import timezone

from apps.accounts.models import User
from apps.common.errors import ErrorCode, ProblemDetailException
from apps.common.ids import generate_job_id, generate_profile_id
from apps.common.permissions import log_admin_access
from apps.common.request_id import current_request_id, stamp_outbound
from apps.common.validators.audio import validate_audio_file
from apps.common.validators.pt_file import validate_pt_structure
from apps.jobs.models import Job
from apps.voices.models import VoiceProfile

PROFILES_CONTAINER = "profiles"
OUTPUTS_CONTAINER = "outputs"
TMP_CONTAINER = "tmp"

DEFAULT_SAS_TTL_MINUTES = 60


class _StorageLike(Protocol):
    def upload(
        self, container: str, blob_path: str, data: bytes, *, overwrite: bool = ...
    ) -> None: ...

    def delete(self, container: str, blob_path: str) -> None: ...

    def read_sas_url(
        self, container: str, blob_path: str, *, minutes: int = ...
    ) -> str: ...


class _QueueLike(Protocol):
    def enqueue(self, payload: dict[str, Any]) -> None: ...


class VoiceProfileService:
    def __init__(self, *, storage: _StorageLike, queue: _QueueLike) -> None:
        self._storage = storage
        self._queue = queue

    # ------------------------------------------------------------------
    # F-02: upload .pt
    # ------------------------------------------------------------------
    def upload_pt_file(
        self, *, owner: User, pt_data: bytes, name: str | None
    ) -> VoiceProfile:
        result = validate_pt_structure(pt_data)
        profile_id = generate_profile_id()
        blob_key = self._profiles_blob_key(owner_id=owner.id, profile_id=profile_id)
        self._storage.upload(
            PROFILES_CONTAINER, blob_key, pt_data, overwrite=False
        )
        return VoiceProfile.objects.create(
            id=profile_id,
            owner=owner,
            name=name or "",
            source=VoiceProfile.Source.UPLOADED,
            blob_path=f"{PROFILES_CONTAINER}/{blob_key}",
            size_bytes=result.size_bytes,
            sha256=result.sha256,
        )

    # ------------------------------------------------------------------
    # F-01: create profile from reference audio (asynchronous)
    # ------------------------------------------------------------------
    def create_from_audio(
        self,
        *,
        owner: User,
        ref_audio: bytes,
        ref_audio_filename: str,
        ref_text: str | None,
        x_vector_only: bool,
        name: str | None,
        ref_audio_content_type: str | None = None,
    ) -> tuple[VoiceProfile, Job]:
        if not x_vector_only and not (ref_text or "").strip():
            raise ProblemDetailException(
                ErrorCode.REF_TEXT_REQUIRED,
                "ref_text is required when x_vector_only=false",
            )
        validate_audio_file(
            ref_audio,
            filename=ref_audio_filename,
            content_type=ref_audio_content_type,
        )

        profile_id = generate_profile_id()
        job_id = generate_job_id()

        # 1) stage the reference audio in tmp/ so the worker can pull it.
        tmp_key = self._tmp_blob_key(
            owner_id=owner.id, filename=ref_audio_filename
        )
        self._storage.upload(TMP_CONTAINER, tmp_key, ref_audio, overwrite=False)

        # 2) register the placeholder profile + job rows so callers receive a
        #    deterministic profile ID immediately.
        profile_blob_key = self._profiles_blob_key(
            owner_id=owner.id, profile_id=profile_id
        )
        profile = VoiceProfile.objects.create(
            id=profile_id,
            owner=owner,
            name=name or "",
            source=VoiceProfile.Source.GENERATED,
            x_vector_only=x_vector_only,
            ref_text=(ref_text or ""),
            blob_path=f"{PROFILES_CONTAINER}/{profile_blob_key}",
            size_bytes=0,
            sha256="",
        )
        job = Job.objects.create(
            id=job_id,
            owner=owner,
            type=Job.Type.CREATE_PROFILE,
            status=Job.Status.PENDING,
            params_json={
                "profile_id": profile_id,
                "x_vector_only": x_vector_only,
                "name": name or "",
            },
        )

        # 3) enqueue the dispatch message (request_id is auto-stamped).
        message = stamp_outbound(
            {
                "job_id": job_id,
                "job_type": "create_profile",
                "owner_id": str(owner.id),
                "ref_audio_blob_path": f"{TMP_CONTAINER}/{tmp_key}",
                "ref_text": ref_text,
                "x_vector_only": x_vector_only,
                "output_blob_path": profile.blob_path,
            }
        )
        message.setdefault("request_id", current_request_id() or "")
        self._queue.enqueue(message)
        return profile, job

    # ------------------------------------------------------------------
    # F-05: listing / detail / SAS / logical delete
    # ------------------------------------------------------------------
    def list_for_owner(self, owner: User) -> QuerySet[VoiceProfile]:
        return (
            VoiceProfile.objects.filter(owner=owner, deleted_at__isnull=True)
            .order_by("-created_at")
        )

    def get_for_owner(self, *, profile_id: str, user: User) -> VoiceProfile:
        try:
            profile = VoiceProfile.objects.get(
                pk=profile_id, deleted_at__isnull=True
            )
        except VoiceProfile.DoesNotExist as exc:
            raise ProblemDetailException(
                ErrorCode.NOT_FOUND, f"voice profile not found: {profile_id}"
            ) from exc
        if profile.owner_id == user.id:
            return profile
        if user.is_admin:
            log_admin_access(
                user=user,
                method="GET",
                path=f"/voices/profiles/{profile_id}",
                target_id=profile_id,
                owner_id=str(profile.owner_id),
            )
            return profile
        raise ProblemDetailException(
            ErrorCode.FORBIDDEN,
            f"voice profile {profile_id} is not accessible to this user",
        )

    def generate_sas_url(
        self, profile: VoiceProfile, *, minutes: int = DEFAULT_SAS_TTL_MINUTES
    ) -> str:
        container, _, key = profile.blob_path.partition("/")
        return self._storage.read_sas_url(container, key, minutes=minutes)

    def logical_delete(self, *, profile_id: str, user: User) -> VoiceProfile:
        profile = self.get_for_owner(profile_id=profile_id, user=user)
        profile.deleted_at = timezone.now()
        profile.save(update_fields=["deleted_at"])
        return profile

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _profiles_blob_key(*, owner_id: uuid.UUID, profile_id: str) -> str:
        return f"{owner_id}/{profile_id}.pt"

    @staticmethod
    def _tmp_blob_key(*, owner_id: uuid.UUID, filename: str) -> str:
        from pathlib import PurePath

        suffix = PurePath(filename).suffix.lower() or ".bin"
        return f"{owner_id}/{uuid.uuid4().hex}{suffix}"


__all__ = [
    "DEFAULT_SAS_TTL_MINUTES",
    "OUTPUTS_CONTAINER",
    "PROFILES_CONTAINER",
    "TMP_CONTAINER",
    "VoiceProfileService",
]
