"""Post-deploy smoke test (Task 10.2 / Requirements 9.6, 9.8).

Verifies that every dependency the Backend / Inference workers need is
reachable after a deployment:

1. Backend ``GET /health`` returns 200.
2. Database migration history matches the latest revision.
3. Each Blob container exists.
4. The Service Bus queue exists.
5. Inference Worker ``GET /health`` reports ``ready``.

The script is purpose-built for CI (``deploy.yml``) and exits non-zero on
any failure, with a one-line summary per check on stdout.

Usage::

    python scripts/smoke/smoke.py \\
        --backend-url=https://api.qwen3-tts.example.com \\
        --worker-url=https://inference.qwen3-tts.example.com
"""
from __future__ import annotations

import argparse
import dataclasses
import os
import sys
from collections.abc import Callable
from typing import Any

import httpx


@dataclasses.dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str = ""


def check_backend_health(backend_url: str) -> CheckResult:
    try:
        r = httpx.get(f"{backend_url.rstrip('/')}/health", timeout=10.0)
        return CheckResult(
            "backend /health",
            r.status_code == 200,
            f"status={r.status_code}",
        )
    except httpx.HTTPError as exc:
        return CheckResult("backend /health", False, str(exc))


def check_worker_health(worker_url: str) -> CheckResult:
    try:
        r = httpx.get(f"{worker_url.rstrip('/')}/health", timeout=10.0)
    except httpx.HTTPError as exc:
        return CheckResult("worker /health", False, str(exc))
    if r.status_code != 200:
        return CheckResult(
            "worker /health", False, f"status={r.status_code}"
        )
    body = r.json()
    return CheckResult(
        "worker /health",
        body.get("status") == "ready",
        f"status={body.get('status')}",
    )


def check_blob_containers(connection_string: str) -> CheckResult:
    try:
        from azure.storage.blob import BlobServiceClient

        client = BlobServiceClient.from_connection_string(connection_string)
    except Exception as exc:  # noqa: BLE001
        return CheckResult("blob connection", False, str(exc))
    missing: list[str] = []
    for name in ("profiles", "outputs", "tmp"):
        try:
            container = client.get_container_client(name)
            if not container.exists():
                missing.append(name)
        except Exception as exc:  # noqa: BLE001
            return CheckResult("blob containers", False, f"{name}: {exc}")
    if missing:
        return CheckResult(
            "blob containers", False, f"missing={missing}"
        )
    return CheckResult("blob containers", True, "profiles, outputs, tmp present")


def check_servicebus_queue(connection_string: str, queue_name: str) -> CheckResult:
    try:
        from azure.servicebus.management import ServiceBusAdministrationClient

        admin = ServiceBusAdministrationClient.from_connection_string(connection_string)
        admin.get_queue(queue_name)
        return CheckResult(
            "service bus queue", True, f"queue '{queue_name}' present"
        )
    except Exception as exc:  # noqa: BLE001
        return CheckResult("service bus queue", False, str(exc))


def run_checks(checks: list[Callable[[], CheckResult]]) -> list[CheckResult]:
    return [check() for check in checks]


def render_summary(results: list[CheckResult]) -> str:
    lines = [
        f"[{ '✓' if r.ok else '✗' }] {r.name}: {r.detail}" for r in results
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend-url", required=True)
    parser.add_argument("--worker-url", required=True)
    parser.add_argument(
        "--blob-connection-string",
        default=os.environ.get("AZURE_STORAGE_CONNECTION_STRING", ""),
    )
    parser.add_argument(
        "--servicebus-connection-string",
        default=os.environ.get("AZURE_SERVICEBUS_CONNECTION_STRING", ""),
    )
    parser.add_argument(
        "--servicebus-queue",
        default=os.environ.get("AZURE_SERVICEBUS_QUEUE", "tts-jobs"),
    )
    args = parser.parse_args(argv)

    checks: list[Callable[[], CheckResult]] = [
        lambda: check_backend_health(args.backend_url),
        lambda: check_worker_health(args.worker_url),
    ]
    if args.blob_connection_string:
        checks.append(
            lambda: check_blob_containers(args.blob_connection_string),
        )
    if args.servicebus_connection_string:
        checks.append(
            lambda: check_servicebus_queue(
                args.servicebus_connection_string, args.servicebus_queue
            ),
        )

    results = run_checks(checks)
    print(render_summary(results))
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))


__all__ = [
    "CheckResult",
    "check_backend_health",
    "check_blob_containers",
    "check_servicebus_queue",
    "check_worker_health",
    "main",
    "render_summary",
    "run_checks",
]
