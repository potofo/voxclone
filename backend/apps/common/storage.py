"""Azure Blob Storage abstraction (Requirements 1.1, 5.3, 10.1-10.4).

Wraps :class:`azure.storage.blob.BlobServiceClient` with:

* idempotent upload / download / delete / exists primitives
* SAS-URL minting for both read (default 60 minutes) and write access
* a 3-attempt exponential-backoff retry loop for transient failures
* exception types that map cleanly onto our Problem Details catalogue

The Azure SDK objects are passed in via ``blob_service_client`` so unit tests
can substitute a fake implementation without touching the network. Production
code constructs the client via :py:meth:`BlobStorageClient.from_settings`.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Any

from azure.core.exceptions import (
    ResourceExistsError,
    ResourceNotFoundError,
    ServiceRequestError,
    ServiceResponseError,
)
from azure.storage.blob import (
    BlobSasPermissions,
    BlobServiceClient,
    generate_blob_sas,
)

# ---------------------------------------------------------------------------
# Public exception hierarchy
# ---------------------------------------------------------------------------

class BlobStorageError(Exception):
    """Base error raised by :class:`BlobStorageClient`."""


class BlobNotFoundError(BlobStorageError):
    """The requested blob does not exist."""


class BlobAlreadyExistsError(BlobStorageError):
    """A blob with the same name exists and ``overwrite=False`` was set."""


# ---------------------------------------------------------------------------
# SAS permission helper (so tests can introspect what permissions were asked)
# ---------------------------------------------------------------------------

class SasPermission(Enum):
    READ = "read"
    WRITE = "write"

    def applies_to(self, permissions: BlobSasPermissions) -> bool:
        if self is SasPermission.READ:
            return getattr(permissions, "read", False)
        if self is SasPermission.WRITE:
            return getattr(permissions, "write", False) and getattr(
                permissions, "create", False
            )
        return False  # pragma: no cover - defensive


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BlobStorageConfig:
    account_name: str
    account_key: str
    account_url: str
    profiles_container: str = "profiles"
    outputs_container: str = "outputs"
    tmp_container: str = "tmp"
    sas_default_minutes: int = 60

    @classmethod
    def from_connection_string(
        cls, connection_string: str, *, sas_default_minutes: int = 60
    ) -> BlobStorageConfig:
        parts = _parse_connection_string(connection_string)
        account_name = parts.get("AccountName", "")
        account_key = parts.get("AccountKey", "")
        endpoint = (
            parts.get("BlobEndpoint")
            or f"https://{account_name}.blob.core.windows.net"
        )
        return cls(
            account_name=account_name,
            account_key=account_key,
            account_url=endpoint,
            sas_default_minutes=sas_default_minutes,
        )

    @classmethod
    def from_settings(cls, settings: Any) -> BlobStorageConfig:
        return cls.from_connection_string(settings.AZURE_STORAGE_CONNECTION_STRING)


def _parse_connection_string(value: str) -> dict[str, str]:
    return dict(
        item.split("=", 1)
        for item in value.split(";")
        if "=" in item
    )


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

_DEFAULT_RETRYABLE: tuple[type[Exception], ...] = (
    ServiceRequestError,
    ServiceResponseError,
)


class BlobStorageClient:
    def __init__(
        self,
        config: BlobStorageConfig,
        *,
        blob_service_client: Any | None = None,
        retry_attempts: int = 3,
        retry_initial_delay: float = 1.0,
        retryable_exceptions: tuple[type[Exception], ...] = _DEFAULT_RETRYABLE,
        not_found_exceptions: tuple[type[Exception], ...] = (ResourceNotFoundError,),
        already_exists_exceptions: tuple[type[Exception], ...] = (ResourceExistsError,),
    ) -> None:
        self.config = config
        self._client = blob_service_client or BlobServiceClient(
            account_url=config.account_url,
            credential=config.account_key,
        )
        self._retry_attempts = max(retry_attempts, 1)
        self._retry_initial_delay = max(retry_initial_delay, 0)
        self._retryable = retryable_exceptions
        self._not_found = not_found_exceptions
        self._already_exists = already_exists_exceptions

    # ------------------------------------------------------------------
    @classmethod
    def from_settings(cls, settings: Any, **overrides: Any) -> BlobStorageClient:
        return cls(BlobStorageConfig.from_settings(settings), **overrides)

    # ------------------------------------------------------------------
    # Primitive operations
    # ------------------------------------------------------------------
    def upload(
        self,
        container: str,
        blob_path: str,
        data: bytes,
        *,
        overwrite: bool = False,
        content_type: str | None = None,
    ) -> None:
        kwargs: dict[str, Any] = {"overwrite": overwrite}
        if content_type is not None:
            kwargs["content_type"] = content_type

        def _do_upload() -> None:
            blob = self._client.get_container_client(container).get_blob_client(
                blob_path
            )
            blob.upload_blob(data, **kwargs)

        self._with_retry(
            _do_upload,
            already_exists_message=f"blob already exists: {container}/{blob_path}",
        )

    def download(self, container: str, blob_path: str) -> bytes:
        def _do_download() -> bytes:
            blob = self._client.get_container_client(container).get_blob_client(
                blob_path
            )
            try:
                stream = blob.download_blob()
            except self._not_found as exc:
                raise BlobNotFoundError(
                    f"blob not found: {container}/{blob_path}"
                ) from exc
            return stream.readall()

        return self._with_retry(_do_download)

    def delete(self, container: str, blob_path: str) -> None:
        def _do_delete() -> None:
            blob = self._client.get_container_client(container).get_blob_client(
                blob_path
            )
            try:
                blob.delete_blob()
            except self._not_found as exc:
                raise BlobNotFoundError(
                    f"blob not found: {container}/{blob_path}"
                ) from exc

        self._with_retry(_do_delete)

    def exists(self, container: str, blob_path: str) -> bool:
        blob = self._client.get_container_client(container).get_blob_client(blob_path)
        return bool(blob.exists())

    # ------------------------------------------------------------------
    # SAS URL minting
    # ------------------------------------------------------------------
    def read_sas_url(
        self, container: str, blob_path: str, *, minutes: int | None = None
    ) -> str:
        return self._sas_url(
            container,
            blob_path,
            permissions=BlobSasPermissions(read=True),
            minutes=minutes,
        )

    def write_sas_url(
        self, container: str, blob_path: str, *, minutes: int | None = None
    ) -> str:
        return self._sas_url(
            container,
            blob_path,
            permissions=BlobSasPermissions(create=True, write=True),
            minutes=minutes,
        )

    def _sas_url(
        self,
        container: str,
        blob_path: str,
        *,
        permissions: BlobSasPermissions,
        minutes: int | None,
    ) -> str:
        ttl_minutes = minutes if minutes is not None else self.config.sas_default_minutes
        expiry = datetime.now(UTC) + timedelta(minutes=ttl_minutes)
        token = generate_blob_sas(
            account_name=self.config.account_name,
            container_name=container,
            blob_name=blob_path,
            account_key=self.config.account_key,
            permission=permissions,
            expiry=expiry,
        )
        base_url = self.config.account_url.rstrip("/")
        return f"{base_url}/{container}/{blob_path}?{token}"

    # ------------------------------------------------------------------
    # Retry loop
    # ------------------------------------------------------------------
    def _with_retry(self, fn, *, already_exists_message: str | None = None):
        delay = self._retry_initial_delay
        last_exc: Exception | None = None
        for attempt in range(self._retry_attempts):
            try:
                return fn()
            except self._already_exists as exc:
                raise BlobAlreadyExistsError(already_exists_message or str(exc)) from exc
            except BlobNotFoundError:
                # Mapped already; never retry NotFound.
                raise
            except self._retryable as exc:
                last_exc = exc
                if attempt < self._retry_attempts - 1 and delay > 0:
                    time.sleep(delay)
                delay = max(delay * 2, self._retry_initial_delay)
                continue
        raise BlobStorageError(
            f"transient failure after {self._retry_attempts} attempts"
        ) from last_exc


__all__ = [
    "BlobAlreadyExistsError",
    "BlobNotFoundError",
    "BlobStorageClient",
    "BlobStorageConfig",
    "BlobStorageError",
    "SasPermission",
]
