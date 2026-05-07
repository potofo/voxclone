"""Tests for blob-container bootstrap helper (Requirements 8.8 setup path)."""
from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from apps.common.bootstrap import BootstrapResult, ensure_blob_containers


class _StubContainer:
    def __init__(self, *, exists_return: bool) -> None:
        self._exists_return = exists_return
        self.create_called = False

    def exists(self) -> bool:
        return self._exists_return

    def create_container(self) -> None:
        self.create_called = True


class _StubBlobService:
    def __init__(self, exist_map: dict[str, bool]) -> None:
        self._exist_map = exist_map
        self.containers: dict[str, _StubContainer] = {}

    def get_container_client(self, name: str) -> _StubContainer:
        if name not in self.containers:
            self.containers[name] = _StubContainer(exists_return=self._exist_map[name])
        return self.containers[name]


class TestEnsureBlobContainers:
    def test_creates_each_missing_container(self) -> None:
        svc = _StubBlobService({"profiles": False, "outputs": False, "tmp": False})
        result = ensure_blob_containers(svc, ["profiles", "outputs", "tmp"])
        assert result == BootstrapResult(
            created=("profiles", "outputs", "tmp"),
            already_existed=(),
        )
        assert all(c.create_called for c in svc.containers.values())

    def test_skips_containers_that_already_exist(self) -> None:
        svc = _StubBlobService({"profiles": True, "outputs": False, "tmp": True})
        result = ensure_blob_containers(svc, ["profiles", "outputs", "tmp"])
        assert result.created == ("outputs",)
        assert result.already_existed == ("profiles", "tmp")
        assert not svc.containers["profiles"].create_called
        assert svc.containers["outputs"].create_called
        assert not svc.containers["tmp"].create_called

    def test_idempotent_repeated_calls(self) -> None:
        svc = _StubBlobService({"profiles": False})
        first = ensure_blob_containers(svc, ["profiles"])
        # Simulate that ``profiles`` now exists for the second call.
        svc._exist_map["profiles"] = True
        svc.containers.pop("profiles")
        second = ensure_blob_containers(svc, ["profiles"])
        assert first.created == ("profiles",)
        assert second.created == ()
        assert second.already_existed == ("profiles",)

    def test_uses_create_container_fallback_when_exists_method_missing(self) -> None:
        # SDKs without ``exists`` should still be supported.
        client = MagicMock(spec=["create_container"])
        client.create_container.return_value = None
        svc = MagicMock()
        svc.get_container_client.return_value = client
        result = ensure_blob_containers(svc, ["legacy"])
        assert result.created == ("legacy",)


def test_create_container_invoked_with_no_args() -> None:
    """Regression: SDK signatures vary; we should not pass extra kwargs."""
    captured: dict[str, Any] = {}

    class _Container:
        def exists(self) -> bool:
            return False

        def create_container(self, **kwargs: Any) -> None:
            captured["kwargs"] = kwargs

    class _Service:
        def get_container_client(self, name: str) -> _Container:
            return _Container()

    ensure_blob_containers(_Service(), ["x"])
    assert captured["kwargs"] == {}
