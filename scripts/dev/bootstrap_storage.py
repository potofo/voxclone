"""Idempotent bootstrap for the local Azurite emulator.

Creates the ``profiles`` / ``outputs`` / ``tmp`` containers from environment
variables. Called by the docker-compose ``bootstrap`` one-shot service.

Usage:
    python scripts/dev/bootstrap_storage.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> int:
    # Allow importing the shared helper without installing the backend pkg.
    repo_root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo_root / "backend"))

    from apps.common.bootstrap import ensure_blob_containers
    from azure.storage.blob import BlobServiceClient

    connection = os.environ["AZURE_STORAGE_CONNECTION_STRING"]
    containers = [
        os.environ.get("AZURE_BLOB_CONTAINER_PROFILES", "profiles"),
        os.environ.get("AZURE_BLOB_CONTAINER_OUTPUTS", "outputs"),
        os.environ.get("AZURE_BLOB_CONTAINER_TMP", "tmp"),
    ]

    client = BlobServiceClient.from_connection_string(connection)
    result = ensure_blob_containers(client, containers)

    print(f"Bootstrap complete: created={list(result.created)}, "
          f"already_existed={list(result.already_existed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
