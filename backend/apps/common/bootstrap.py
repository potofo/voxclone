"""Storage bootstrap helpers.

Used both by the docker-compose ``bootstrap`` one-shot service (via
``scripts/dev/bootstrap_storage.py``) and by integration test setup.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class BootstrapResult:
    created: tuple[str, ...]
    already_existed: tuple[str, ...]


class _BlobServiceClientLike:
    """Structural typing protocol for testing without azure-sdk."""

    def get_container_client(self, name: str): ...  # pragma: no cover


def ensure_blob_containers(
    blob_service_client: _BlobServiceClientLike,
    container_names: Iterable[str],
) -> BootstrapResult:
    """Create each container if it does not already exist.

    Returns a :class:`BootstrapResult` describing which were created vs
    pre-existing so callers (CLI / tests) can log + assert idempotency.
    """
    created: list[str] = []
    existed: list[str] = []
    for name in container_names:
        client = blob_service_client.get_container_client(name)
        if _container_exists(client):
            existed.append(name)
        else:
            client.create_container()
            created.append(name)
    return BootstrapResult(tuple(created), tuple(existed))


def _container_exists(container_client: object) -> bool:
    exists = getattr(container_client, "exists", None)
    if callable(exists):
        return bool(exists())
    # Fallback: try-create and inspect for ResourceExistsError. Kept for
    # SDKs whose ContainerClient predates ``exists``.
    try:
        container_client.create_container()  # type: ignore[attr-defined]
        return False
    except Exception:  # pragma: no cover - last-resort fallback
        return True
