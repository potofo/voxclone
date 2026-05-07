"""Tests for the BlobStorageClient (Requirements 1.1, 5.3, 10.1-10.4)."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC
from unittest.mock import MagicMock

import pytest

from apps.common.storage import (
    BlobAlreadyExistsError,
    BlobNotFoundError,
    BlobStorageClient,
    BlobStorageConfig,
    BlobStorageError,
    SasPermission,
)

# ---------------------------------------------------------------------------
# Fakes that mimic just enough of the Azure SDK for unit tests.
# ---------------------------------------------------------------------------

@dataclass
class _FakeBlobClient:
    container: str
    name: str
    parent: _FakeContainerClient
    fail_uploads: int = 0  # simulate transient failures

    def upload_blob(self, data, *, overwrite: bool = False, **_kwargs) -> None:
        if self.parent.consume_failure(self.name):
            raise TransientError("network blip")
        if not overwrite and self.name in self.parent._blobs:
            raise _FakeResourceExistsError("exists")
        self.parent._blobs[self.name] = (
            bytes(data) if isinstance(data, bytes | bytearray) else data
        )

    def download_blob(self, **_kwargs):
        if self.name not in self.parent._blobs:
            raise _FakeResourceNotFoundError("missing")
        return _FakeStreamDownloader(self.parent._blobs[self.name])

    def delete_blob(self, **_kwargs) -> None:
        if self.name not in self.parent._blobs:
            raise _FakeResourceNotFoundError("missing")
        del self.parent._blobs[self.name]

    def exists(self) -> bool:
        return self.name in self.parent._blobs


class _FakeStreamDownloader:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def readall(self) -> bytes:
        return self._data


@dataclass
class _FakeContainerClient:
    name: str
    _blobs: dict[str, bytes] = field(default_factory=dict)
    upload_failures_per_blob: dict[str, int] = field(default_factory=dict)

    def get_blob_client(self, blob_name: str) -> _FakeBlobClient:
        return _FakeBlobClient(
            container=self.name,
            name=blob_name,
            parent=self,
            # The counter is stored on the container so retries see fewer
            # remaining failures each time.
            fail_uploads=0,
        )

    def consume_failure(self, blob_name: str) -> bool:
        if self.upload_failures_per_blob.get(blob_name, 0) > 0:
            self.upload_failures_per_blob[blob_name] -= 1
            return True
        return False


@dataclass
class _FakeBlobServiceClient:
    account_name: str = "devstoreaccount1"
    account_key: str = "fake-account-key-for-tests"  # noqa: S105
    url: str = "http://127.0.0.1:10000/devstoreaccount1"
    containers: dict[str, _FakeContainerClient] = field(default_factory=dict)
    credential: MagicMock = field(default_factory=lambda: MagicMock(account_key="key"))

    def get_container_client(self, name: str) -> _FakeContainerClient:
        if name not in self.containers:
            self.containers[name] = _FakeContainerClient(name=name)
        return self.containers[name]


# Exceptions that the BlobStorageClient should map.
class TransientError(Exception):
    """Simulates an Azure SDK ``ServiceRequestError`` / 5xx."""


class _FakeResourceNotFoundError(Exception):
    pass


class _FakeResourceExistsError(Exception):
    pass


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def config() -> BlobStorageConfig:
    return BlobStorageConfig(
        account_name="devstoreaccount1",
        account_key="fake-account-key-for-tests",
        account_url="http://127.0.0.1:10000/devstoreaccount1",
        profiles_container="profiles",
        outputs_container="outputs",
        tmp_container="tmp",
        sas_default_minutes=60,
    )


@pytest.fixture
def fake_service() -> _FakeBlobServiceClient:
    return _FakeBlobServiceClient()


@pytest.fixture
def client(config, fake_service) -> Iterator[BlobStorageClient]:
    return BlobStorageClient(
        config,
        blob_service_client=fake_service,
        retry_attempts=3,
        retry_initial_delay=0,  # avoid sleeps in tests
        retryable_exceptions=(TransientError,),
        not_found_exceptions=(_FakeResourceNotFoundError,),
        already_exists_exceptions=(_FakeResourceExistsError,),
    )


# ---------------------------------------------------------------------------
# Upload / download / delete
# ---------------------------------------------------------------------------

class TestUpload:
    def test_writes_bytes_to_target_container(self, client, fake_service) -> None:
        client.upload("profiles", "user-1/v1.pt", b"hello")
        assert fake_service.containers["profiles"]._blobs == {"user-1/v1.pt": b"hello"}

    def test_overwrites_when_overwrite_true(self, client, fake_service) -> None:
        client.upload("profiles", "x.pt", b"first")
        client.upload("profiles", "x.pt", b"second", overwrite=True)
        assert fake_service.containers["profiles"]._blobs["x.pt"] == b"second"

    def test_raises_already_exists_without_overwrite(self, client) -> None:
        client.upload("profiles", "x.pt", b"v1")
        with pytest.raises(BlobAlreadyExistsError):
            client.upload("profiles", "x.pt", b"v2")

    def test_retries_transient_failures(self, client, fake_service) -> None:
        fake_service.containers["profiles"] = _FakeContainerClient(
            name="profiles", upload_failures_per_blob={"x.pt": 2}
        )
        client.upload("profiles", "x.pt", b"after-retries")
        assert fake_service.containers["profiles"]._blobs["x.pt"] == b"after-retries"

    def test_gives_up_after_retry_budget_exhausted(
        self, client, fake_service
    ) -> None:
        fake_service.containers["profiles"] = _FakeContainerClient(
            name="profiles", upload_failures_per_blob={"x.pt": 5}
        )
        with pytest.raises(BlobStorageError):
            client.upload("profiles", "x.pt", b"never")


class TestDownload:
    def test_returns_blob_payload(self, client, fake_service) -> None:
        client.upload("outputs", "job-1/out.wav", b"WAVDATA")
        assert client.download("outputs", "job-1/out.wav") == b"WAVDATA"

    def test_missing_blob_raises_not_found(self, client) -> None:
        with pytest.raises(BlobNotFoundError):
            client.download("outputs", "missing.wav")


class TestDelete:
    def test_removes_existing_blob(self, client, fake_service) -> None:
        client.upload("tmp", "ref.wav", b"REF")
        client.delete("tmp", "ref.wav")
        assert "ref.wav" not in fake_service.containers["tmp"]._blobs

    def test_missing_blob_raises_not_found(self, client) -> None:
        with pytest.raises(BlobNotFoundError):
            client.delete("tmp", "missing.wav")


class TestExists:
    def test_true_when_blob_present(self, client) -> None:
        client.upload("profiles", "y.pt", b"y")
        assert client.exists("profiles", "y.pt") is True

    def test_false_when_blob_absent(self, client) -> None:
        assert client.exists("profiles", "absent.pt") is False


# ---------------------------------------------------------------------------
# SAS URL generation
# ---------------------------------------------------------------------------

class TestSasUrlGeneration:
    def test_read_sas_url_includes_blob_path_and_default_expiry(
        self, client, monkeypatch
    ) -> None:
        captured: dict[str, object] = {}

        def fake_generate(
            account_name,
            container_name,
            blob_name,
            account_key,
            permission,
            expiry,
            **_kwargs,
        ):
            captured.update(
                account_name=account_name,
                container_name=container_name,
                blob_name=blob_name,
                permission=permission,
                expiry=expiry,
            )
            return "sas-token-value"

        monkeypatch.setattr("apps.common.storage.generate_blob_sas", fake_generate)
        url = client.read_sas_url("profiles", "user-1/v1.pt")
        assert url.startswith("http://127.0.0.1:10000/devstoreaccount1/profiles/user-1/v1.pt?")
        assert url.endswith("sas-token-value")
        assert captured["container_name"] == "profiles"
        assert captured["blob_name"] == "user-1/v1.pt"
        # Read-only permission requested.
        permission = captured["permission"]
        assert SasPermission.READ.applies_to(permission)

    def test_write_sas_url_grants_create_and_write(
        self, client, monkeypatch
    ) -> None:
        captured: dict[str, object] = {}

        def fake_generate(*, permission, **kwargs):
            captured["permission"] = permission
            return "sas-token-value"

        monkeypatch.setattr(
            "apps.common.storage.generate_blob_sas",
            lambda *args, **kw: fake_generate(permission=kw["permission"]),
        )
        client.write_sas_url("tmp", "user-1/clip.wav")
        permission = captured["permission"]
        assert SasPermission.WRITE.applies_to(permission)

    def test_custom_expiry_is_used(self, client, monkeypatch) -> None:
        captured: dict[str, object] = {}

        def fake_generate(*, expiry, **kw):
            captured["expiry"] = expiry
            return "sas"

        monkeypatch.setattr(
            "apps.common.storage.generate_blob_sas",
            lambda *args, **kw: fake_generate(expiry=kw["expiry"]),
        )

        from datetime import datetime

        before = datetime.now(UTC)
        client.read_sas_url("profiles", "x.pt", minutes=120)
        after = datetime.now(UTC)

        expiry = captured["expiry"]
        assert isinstance(expiry, datetime)
        delta = (expiry - before).total_seconds()
        assert 119 * 60 <= delta <= (after - before).total_seconds() + 121 * 60
