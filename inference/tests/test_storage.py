"""Tests for the inference-side blob storage adapter (Requirements 1.1, 3.3, 4.2)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pytest

from app.storage import (
    InferenceBlobStorage,
    InferenceStorageError,
    LocalScratch,
)

# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

@dataclass
class _FakeBlob:
    container: str
    name: str
    parent: _FakeContainer

    def upload_blob(self, data, *, overwrite=False, **_kwargs) -> None:
        self.parent.blobs[self.name] = (
            bytes(data) if isinstance(data, bytes | bytearray) else data
        )

    def download_blob(self, **_kwargs):
        if self.name not in self.parent.blobs:
            raise _NotFound("missing")
        return _Stream(self.parent.blobs[self.name])

    def delete_blob(self, **_kwargs) -> None:
        self.parent.blobs.pop(self.name, None)


class _Stream:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def readall(self) -> bytes:
        return self._data


@dataclass
class _FakeContainer:
    name: str
    blobs: dict[str, bytes] = field(default_factory=dict)
    fail_count: int = 0

    def get_blob_client(self, name: str) -> _FakeBlob:
        if self.fail_count > 0:
            self.fail_count -= 1

            class _Failing:
                def upload_blob(self, *a, **k):
                    raise _Transient("network blip")

                def download_blob(self, *a, **k):
                    raise _Transient("network blip")

                def delete_blob(self, *a, **k):
                    raise _Transient("network blip")

            return _Failing()
        return _FakeBlob(container=self.name, name=name, parent=self)


class _FakeService:
    def __init__(self) -> None:
        self.containers: dict[str, _FakeContainer] = {}

    def get_container_client(self, name: str) -> _FakeContainer:
        return self.containers.setdefault(name, _FakeContainer(name=name))


class _Transient(Exception):
    pass


class _NotFound(Exception):
    pass


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def service() -> _FakeService:
    return _FakeService()


@pytest.fixture
def storage(service) -> InferenceBlobStorage:
    return InferenceBlobStorage(
        blob_service_client=service,
        retry_attempts=3,
        retry_initial_delay=0,
        retryable_exceptions=(_Transient,),
        not_found_exceptions=(_NotFound,),
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestDownloadToFile:
    def test_writes_blob_payload_to_destination(
        self, storage: InferenceBlobStorage, service: _FakeService, tmp_path: Path
    ) -> None:
        service.get_container_client("profiles").blobs["u/x.pt"] = b"PROFILEBYTES"
        target = tmp_path / "x.pt"
        storage.download_to_file("profiles", "u/x.pt", target)
        assert target.read_bytes() == b"PROFILEBYTES"

    def test_missing_blob_raises_not_found(
        self, storage: InferenceBlobStorage, tmp_path: Path
    ) -> None:
        with pytest.raises(InferenceStorageError, match="not found"):
            storage.download_to_file("profiles", "u/missing.pt", tmp_path / "x.pt")

    def test_retries_transient_errors(
        self, storage: InferenceBlobStorage, service: _FakeService, tmp_path: Path
    ) -> None:
        c = service.get_container_client("profiles")
        c.blobs["u/x.pt"] = b"OK"
        c.fail_count = 2  # first 2 attempts fail
        target = tmp_path / "x.pt"
        storage.download_to_file("profiles", "u/x.pt", target)
        assert target.read_bytes() == b"OK"


class TestUploadFromFile:
    def test_writes_local_file_to_blob(
        self, storage: InferenceBlobStorage, service: _FakeService, tmp_path: Path
    ) -> None:
        src = tmp_path / "out.wav"
        src.write_bytes(b"WAVDATA")
        storage.upload_from_file("outputs", "u/job_1.wav", src)
        assert service.containers["outputs"].blobs["u/job_1.wav"] == b"WAVDATA"


class TestUploadBytes:
    def test_writes_bytes_with_overwrite(
        self, storage: InferenceBlobStorage, service: _FakeService
    ) -> None:
        storage.upload_bytes("outputs", "u/job_1.wav", b"v1")
        storage.upload_bytes("outputs", "u/job_1.wav", b"v2")
        assert service.containers["outputs"].blobs["u/job_1.wav"] == b"v2"


class TestDelete:
    def test_idempotent_when_blob_missing(
        self, storage: InferenceBlobStorage
    ) -> None:
        # Should not raise even when the blob does not exist.
        storage.safe_delete("tmp", "u/missing.wav")


# ---------------------------------------------------------------------------
# LocalScratch
# ---------------------------------------------------------------------------

class TestLocalScratch:
    def test_creates_temp_dir_and_cleans_up_after_use(self) -> None:
        with LocalScratch(prefix="qwen3-tts-test-") as scratch:
            file_path = scratch.path("ref.wav")
            file_path.write_bytes(b"abc")
            assert file_path.exists()
            scratch_dir = scratch.dir
        assert not scratch_dir.exists()

    def test_cleans_up_even_when_handler_raises(self) -> None:
        captured: list[Path] = []

        def _raises() -> None:
            with LocalScratch() as scratch:
                captured.append(scratch.dir)
                raise RuntimeError("oops")

        with pytest.raises(RuntimeError):
            _raises()
        assert captured
        assert not captured[0].exists()
