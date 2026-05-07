"""Inference-side blob storage adapter (Requirements 1.1, 3.3, 4.2).

The worker only needs three storage operations:

* download a profile (``.pt``) or reference audio to a local scratch path,
* upload the synthesised WAV to ``outputs/``,
* idempotently delete a blob (used to clean up tmp inputs after success).

We do not reuse :class:`apps.common.storage.BlobStorageClient` from the
backend because the two are deployed as separate workspaces with their own
``pyproject.toml``; sharing code via path imports is brittle. Instead this
module mirrors the interface in a slimmer form and accepts the same
dependency-injected fakes for testing.
"""
from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from azure.core.exceptions import (
    ResourceNotFoundError,
    ServiceRequestError,
    ServiceResponseError,
)
from azure.storage.blob import BlobServiceClient


class InferenceStorageError(Exception):
    """Base error from :class:`InferenceBlobStorage`."""


_DEFAULT_RETRYABLE: tuple[type[Exception], ...] = (
    ServiceRequestError,
    ServiceResponseError,
)


class InferenceBlobStorage:
    """Slim Azure Blob Storage client used by the inference worker."""

    def __init__(
        self,
        *,
        blob_service_client: Any | None = None,
        account_url: str | None = None,
        credential: Any | None = None,
        retry_attempts: int = 3,
        retry_initial_delay: float = 1.0,
        retryable_exceptions: tuple[type[Exception], ...] = _DEFAULT_RETRYABLE,
        not_found_exceptions: tuple[type[Exception], ...] = (ResourceNotFoundError,),
    ) -> None:
        if blob_service_client is None:
            if account_url is None or credential is None:
                raise ValueError(
                    "either blob_service_client or (account_url, credential) is required"
                )
            blob_service_client = BlobServiceClient(
                account_url=account_url, credential=credential
            )
        self._client = blob_service_client
        self._retry_attempts = max(retry_attempts, 1)
        self._retry_initial_delay = max(retry_initial_delay, 0)
        self._retryable = retryable_exceptions
        self._not_found = not_found_exceptions

    # ------------------------------------------------------------------
    def download_to_file(
        self, container: str, blob_path: str, destination: Path
    ) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)

        def _do() -> None:
            blob = self._client.get_container_client(container).get_blob_client(
                blob_path
            )
            try:
                stream = blob.download_blob()
            except self._not_found as exc:
                raise InferenceStorageError(
                    f"blob not found: {container}/{blob_path}"
                ) from exc
            destination.write_bytes(stream.readall())

        self._with_retry(_do)

    def upload_from_file(
        self, container: str, blob_path: str, source: Path
    ) -> None:
        self.upload_bytes(container, blob_path, source.read_bytes())

    def upload_bytes(
        self, container: str, blob_path: str, data: bytes
    ) -> None:
        def _do() -> None:
            blob = self._client.get_container_client(container).get_blob_client(
                blob_path
            )
            blob.upload_blob(data, overwrite=True)

        self._with_retry(_do)

    def safe_delete(self, container: str, blob_path: str) -> None:
        """Delete the blob if it exists; ignore missing or transient failures."""
        try:
            blob = self._client.get_container_client(container).get_blob_client(
                blob_path
            )
            blob.delete_blob()
        except self._not_found:
            return
        except Exception:
            return  # tolerated: this runs in finally blocks during cleanup

    # ------------------------------------------------------------------
    def _with_retry(self, fn) -> None:
        delay = self._retry_initial_delay
        last_exc: Exception | None = None
        for attempt in range(self._retry_attempts):
            try:
                fn()
                return
            except InferenceStorageError:
                raise
            except self._retryable as exc:
                last_exc = exc
                if attempt < self._retry_attempts - 1 and delay > 0:
                    time.sleep(delay)
                delay = max(delay * 2, self._retry_initial_delay)
                continue
        raise InferenceStorageError(
            f"transient failure after {self._retry_attempts} attempts"
        ) from last_exc


# ---------------------------------------------------------------------------
# LocalScratch: temp-dir context manager for inference job working files.
# ---------------------------------------------------------------------------

class LocalScratch:
    """Context manager that creates a fresh temp dir and removes it on exit.

    Worker handlers use it to materialise blob downloads, run inference, and
    have the directory cleaned up via ``finally`` regardless of success or
    failure. (Requirements 4.3 — clean up tmp uploads after processing.)
    """

    def __init__(self, *, prefix: str = "qwen3-tts-") -> None:
        self._prefix = prefix
        self.dir: Path | None = None  # type: ignore[assignment]

    def __enter__(self) -> LocalScratch:
        self.dir = Path(tempfile.mkdtemp(prefix=self._prefix))
        return self

    def __exit__(self, *_exc: object) -> None:
        if self.dir is not None and self.dir.exists():
            shutil.rmtree(self.dir, ignore_errors=True)

    def path(self, name: str) -> Path:
        if self.dir is None:
            raise RuntimeError("LocalScratch must be used as a context manager")
        return self.dir / name


__all__ = [
    "InferenceBlobStorage",
    "InferenceStorageError",
    "LocalScratch",
]
