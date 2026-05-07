"""Service Bus job dispatcher (Requirements 1.6, 3.7, 4.2, 4.3, 6.7).

The dispatcher takes a parsed :class:`JobMessage`, runs the matching
inference path, and emits status callbacks (running / succeeded / failed) via
an injected callable that the worker module wires up to the Backend API.

Dependencies are injected so unit tests can substitute fakes without hitting
real Azure Service Bus / Blob / Backend endpoints.
"""
from __future__ import annotations

import io
import logging
import traceback
from collections.abc import Callable
from typing import Any, Protocol

import torch

from app.schemas import JobMessage, StatusUpdate
from app.storage import LocalScratch

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------

class InferenceTimeoutError(Exception):
    """Raised by the TTS layer (or wrapper) when generation exceeds budget."""


StatusCallback = Callable[[dict[str, Any]], None]


class _TtsLike(Protocol):
    def create_voice_clone_prompt(self, **kwargs: Any) -> dict[str, Any]: ...

    def generate_voice_clone(self, **kwargs: Any) -> bytes: ...


class _StorageLike(Protocol):
    def download_to_file(self, container: str, blob_path: str, destination) -> None: ...

    def upload_from_file(self, container: str, blob_path: str, source) -> None: ...

    def upload_bytes(self, container: str, blob_path: str, data: bytes) -> None: ...

    def safe_delete(self, container: str, blob_path: str) -> None: ...


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _split_blob_path(blob_path: str) -> tuple[str, str]:
    """Split ``container/path/inside.ext`` into ``(container, key)``."""
    container, _, key = blob_path.partition("/")
    if not container or not key:
        raise ValueError(f"blob path missing container prefix: {blob_path!r}")
    return container, key


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

class JobDispatcher:
    """Process a single :class:`JobMessage` end-to-end."""

    def __init__(
        self,
        *,
        tts: _TtsLike,
        storage: _StorageLike,
        status_callback: StatusCallback,
        inference_timeout_seconds: int = 120,
        is_cancelled: Callable[[str], bool] | None = None,
    ) -> None:
        self.tts = tts
        self.storage = storage
        self._send_status = status_callback
        self._timeout_seconds = inference_timeout_seconds
        self._is_cancelled = is_cancelled

    # ------------------------------------------------------------------
    def dispatch(self, message: JobMessage) -> None:
        if self._is_cancelled is not None and self._is_cancelled(message.job_id):
            logger.info(
                "job already cancelled; skipping",
                extra={"job_id": message.job_id},
            )
            return

        self._emit(StatusUpdate(
            job_id=message.job_id,
            status="running",
            request_id=message.request_id,
        ))
        try:
            handler = {
                "create_profile": self._handle_create_profile,
                "synthesize": self._handle_synthesize,
                "clone": self._handle_clone,
            }[message.job_type]
            handler(message)
        except InferenceTimeoutError as exc:
            self._emit(StatusUpdate(
                job_id=message.job_id,
                status="failed",
                error_code="INFERENCE_TIMEOUT",
                error_detail=str(exc),
                request_id=message.request_id,
            ))
        except Exception as exc:
            logger.exception(
                "inference failed",
                extra={"job_id": message.job_id},
            )
            self._emit(StatusUpdate(
                job_id=message.job_id,
                status="failed",
                error_code="INTERNAL_ERROR",
                error_detail=f"{type(exc).__name__}: {exc}",
                request_id=message.request_id,
            ))
        else:
            self._emit(StatusUpdate(
                job_id=message.job_id,
                status="succeeded",
                output_blob_path=message.output_blob_path,
                request_id=message.request_id,
            ))

    # ------------------------------------------------------------------
    # Handlers
    # ------------------------------------------------------------------
    def _handle_create_profile(self, message: JobMessage) -> None:
        assert message.ref_audio_blob_path is not None  # validated upstream
        ref_container, ref_key = _split_blob_path(message.ref_audio_blob_path)
        out_container, out_key = _split_blob_path(message.output_blob_path)

        with LocalScratch() as scratch:
            ref_path = scratch.path("ref-audio")
            try:
                self.storage.download_to_file(ref_container, ref_key, ref_path)
                prompt = self.tts.create_voice_clone_prompt(
                    ref_audio_path=str(ref_path),
                    ref_text=message.ref_text,
                    x_vector_only=message.x_vector_only,
                )
                pt_buffer = io.BytesIO()
                torch.save(prompt, pt_buffer)
                self.storage.upload_bytes(out_container, out_key, pt_buffer.getvalue())
            finally:
                self.storage.safe_delete(ref_container, ref_key)

    def _handle_synthesize(self, message: JobMessage) -> None:
        assert message.profile_blob_path is not None
        assert message.text is not None
        prof_container, prof_key = _split_blob_path(message.profile_blob_path)
        out_container, out_key = _split_blob_path(message.output_blob_path)

        with LocalScratch() as scratch:
            profile_path = scratch.path("voice.pt")
            self.storage.download_to_file(prof_container, prof_key, profile_path)
            voice_clone_prompt = torch.load(profile_path, weights_only=True)
            wav_bytes = self.tts.generate_voice_clone(
                text=message.text,
                voice_clone_prompt=voice_clone_prompt,
                language=message.language,
            )
            wav_path = scratch.path("out.wav")
            wav_path.write_bytes(wav_bytes)
            self.storage.upload_from_file(out_container, out_key, wav_path)

    def _handle_clone(self, message: JobMessage) -> None:
        assert message.ref_audio_blob_path is not None
        assert message.text is not None
        ref_container, ref_key = _split_blob_path(message.ref_audio_blob_path)
        out_container, out_key = _split_blob_path(message.output_blob_path)

        with LocalScratch() as scratch:
            ref_path = scratch.path("ref-audio")
            try:
                self.storage.download_to_file(ref_container, ref_key, ref_path)
                wav_bytes = self.tts.generate_voice_clone(
                    text=message.text,
                    ref_audio_path=str(ref_path),
                    ref_text=message.ref_text,
                    x_vector_only=message.x_vector_only,
                    language=message.language,
                )
                wav_path = scratch.path("out.wav")
                wav_path.write_bytes(wav_bytes)
                self.storage.upload_from_file(out_container, out_key, wav_path)
            finally:
                # Requirement 4.3: tmp reference audio is removed after handling.
                self.storage.safe_delete(ref_container, ref_key)

    # ------------------------------------------------------------------
    def _emit(self, update: StatusUpdate) -> None:
        try:
            self._send_status(update.model_dump())
        except Exception:
            logger.warning(
                "status callback failed: %s",
                traceback.format_exc(),
            )


__all__ = [
    "InferenceTimeoutError",
    "JobDispatcher",
    "StatusCallback",
]
