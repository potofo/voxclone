"""Synthesis service for the voices app (Requirements 3.x, 4.x).

Mirrors the design.md ``SynthesisService`` interface. Splitting it from
``VoiceProfileService`` keeps profile-management concerns (F-01, F-02, F-05)
independent of synthesis (F-03, F-04). The service is the single owner of the
job + Service Bus enqueue logic; views translate HTTP into domain calls and
back.

Sync vs. async semantics for ``/voices/synthesize`` (Requirement 3.2):

* ``async=false`` and ``len(text) <= 200`` ⇒ enqueue, then poll the job row
  for completion up to ``sync_timeout_seconds``. On success return a SAS URL
  for the rendered WAV, on timeout raise ``INFERENCE_TIMEOUT``.
* Otherwise ⇒ enqueue, return job placeholder immediately so the client can
  consume ``/jobs/{id}/stream``.
"""
from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any, Protocol

from apps.accounts.models import User
from apps.common.errors import ErrorCode, ProblemDetailException
from apps.common.ids import generate_job_id
from apps.common.request_id import current_request_id, stamp_outbound
from apps.common.validators.audio import validate_audio_file
from apps.jobs.models import Job
from apps.voices.models import VoiceProfile
from apps.voices.services import (
    OUTPUTS_CONTAINER,
    TMP_CONTAINER,
    VoiceProfileService,
)

SYNC_SYNTH_MAX_TEXT_CHARS = 200
SYNTH_TEXT_MAX_CHARS = 2_000


class _StorageLike(Protocol):
    def upload(self, container: str, blob_path: str, data: bytes, **kwargs: Any) -> None: ...

    def read_sas_url(self, container: str, blob_path: str, *, minutes: int = ...) -> str: ...


class _QueueLike(Protocol):
    def enqueue(self, payload: dict[str, Any]) -> None: ...


@dataclass(frozen=True)
class SynthesisResult:
    """Return shape for both sync and async synthesis paths."""

    job: Job
    sas_url: str | None  # populated only when sync mode succeeds
    profile: VoiceProfile | None  # None for clone (no profile row)


class SynthesisService:
    def __init__(
        self,
        *,
        profile_service: VoiceProfileService,
        storage: _StorageLike,
        queue: _QueueLike,
        sync_timeout_seconds: float = 8.0,
        sync_poll_interval: float = 0.2,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._profile_service = profile_service
        self._storage = storage
        self._queue = queue
        self._sync_timeout_seconds = sync_timeout_seconds
        self._sync_poll_interval = sync_poll_interval
        self._clock = clock
        self._sleep = sleep

    # ------------------------------------------------------------------
    # F-03: synthesize from a registered profile
    # ------------------------------------------------------------------
    def synthesize(
        self,
        *,
        owner: User,
        profile_id: str,
        text: str,
        language: str = "Auto",
        async_mode: bool = True,
    ) -> SynthesisResult:
        if not text:
            raise ProblemDetailException(
                ErrorCode.REF_TEXT_REQUIRED, "text is required"
            )
        if len(text) > SYNTH_TEXT_MAX_CHARS:
            raise ProblemDetailException(
                ErrorCode.TEXT_TOO_LONG,
                f"text exceeds {SYNTH_TEXT_MAX_CHARS} characters",
                extra={"max_chars": SYNTH_TEXT_MAX_CHARS},
            )

        profile = self._profile_service.get_for_owner(
            profile_id=profile_id, user=owner
        )
        job_id = generate_job_id()
        output_blob = self._output_blob_path(owner_id=owner.id, job_id=job_id)
        job = Job.objects.create(
            id=job_id,
            owner=owner,
            type=Job.Type.SYNTHESIZE,
            status=Job.Status.PENDING,
            params_json={
                "profile_id": profile.id,
                "text_length": len(text),
                "language": language,
                "async": async_mode,
            },
        )
        self._queue.enqueue(
            stamp_outbound(
                {
                    "job_id": job.id,
                    "job_type": "synthesize",
                    "owner_id": str(owner.id),
                    "profile_blob_path": profile.blob_path,
                    "text": text,
                    "language": language,
                    "output_blob_path": output_blob,
                    "request_id": current_request_id() or "",
                }
            )
        )
        if not async_mode and len(text) <= SYNC_SYNTH_MAX_TEXT_CHARS:
            return self._wait_for_completion(job=job, profile=profile)
        return SynthesisResult(job=job, sas_url=None, profile=profile)

    # ------------------------------------------------------------------
    # F-04: one-shot clone from reference audio
    # ------------------------------------------------------------------
    def clone(
        self,
        *,
        owner: User,
        ref_audio: bytes,
        ref_audio_filename: str,
        ref_text: str | None,
        text: str,
        language: str = "Auto",
        x_vector_only: bool = False,
        async_mode: bool = True,
        ref_audio_content_type: str | None = None,
    ) -> SynthesisResult:
        if not text:
            raise ProblemDetailException(
                ErrorCode.REF_TEXT_REQUIRED, "text is required"
            )
        if len(text) > SYNTH_TEXT_MAX_CHARS:
            raise ProblemDetailException(
                ErrorCode.TEXT_TOO_LONG,
                f"text exceeds {SYNTH_TEXT_MAX_CHARS} characters",
                extra={"max_chars": SYNTH_TEXT_MAX_CHARS},
            )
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

        job_id = generate_job_id()
        tmp_key = self._tmp_blob_key(
            owner_id=owner.id, filename=ref_audio_filename
        )
        self._storage.upload(TMP_CONTAINER, tmp_key, ref_audio, overwrite=False)
        output_blob = self._output_blob_path(owner_id=owner.id, job_id=job_id)
        job = Job.objects.create(
            id=job_id,
            owner=owner,
            type=Job.Type.CLONE,
            status=Job.Status.PENDING,
            params_json={
                "x_vector_only": x_vector_only,
                "ref_audio_blob_path": f"{TMP_CONTAINER}/{tmp_key}",
                "language": language,
                "text_length": len(text),
                "async": async_mode,
            },
        )
        self._queue.enqueue(
            stamp_outbound(
                {
                    "job_id": job.id,
                    "job_type": "clone",
                    "owner_id": str(owner.id),
                    "ref_audio_blob_path": f"{TMP_CONTAINER}/{tmp_key}",
                    "ref_text": ref_text,
                    "x_vector_only": x_vector_only,
                    "text": text,
                    "language": language,
                    "output_blob_path": output_blob,
                    "request_id": current_request_id() or "",
                }
            )
        )
        if not async_mode and len(text) <= SYNC_SYNTH_MAX_TEXT_CHARS:
            return self._wait_for_completion(job=job, profile=None)
        return SynthesisResult(job=job, sas_url=None, profile=None)

    # ------------------------------------------------------------------
    # Sync polling helper
    # ------------------------------------------------------------------
    def _wait_for_completion(
        self, *, job: Job, profile: VoiceProfile | None
    ) -> SynthesisResult:
        deadline = self._clock() + self._sync_timeout_seconds
        while self._clock() < deadline:
            job.refresh_from_db()
            if job.status == Job.Status.SUCCEEDED:
                output_path = self._output_path_for(job=job)
                container, _, key = output_path.partition("/")
                sas_url = self._storage.read_sas_url(container, key)
                return SynthesisResult(
                    job=job, sas_url=sas_url, profile=profile
                )
            if job.status in (Job.Status.FAILED, Job.Status.CANCELLED):
                self._raise_job_error(job)
            self._sleep(self._sync_poll_interval)
        raise ProblemDetailException(
            ErrorCode.INFERENCE_TIMEOUT,
            f"sync synthesis exceeded {self._sync_timeout_seconds}s",
        )

    def _raise_job_error(self, job: Job) -> None:
        info = job.error_json or {}
        code_value = info.get("code", "INTERNAL_ERROR")
        try:
            code = ErrorCode(code_value)
        except ValueError:
            code = ErrorCode.INTERNAL_ERROR
        raise ProblemDetailException(
            code,
            info.get("detail", f"job {job.id} ended in status {job.status}"),
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _output_path_for(self, *, job: Job) -> str:
        result = job.result_json or {}
        if "output_blob_path" in result:
            return str(result["output_blob_path"])
        return self._output_blob_path(owner_id=job.owner_id, job_id=job.id)

    @staticmethod
    def _output_blob_path(*, owner_id: uuid.UUID, job_id: str) -> str:
        return f"{OUTPUTS_CONTAINER}/{owner_id}/{job_id}.wav"

    @staticmethod
    def _tmp_blob_key(*, owner_id: uuid.UUID, filename: str) -> str:
        suffix = PurePath(filename).suffix.lower() or ".bin"
        return f"{owner_id}/{uuid.uuid4().hex}{suffix}"


__all__ = [
    "SYNC_SYNTH_MAX_TEXT_CHARS",
    "SYNTH_TEXT_MAX_CHARS",
    "SynthesisResult",
    "SynthesisService",
]
