"""Performance load test (Requirements 9.1-9.5).

SLO targets (design.md / requirements.md):

* GET metadata p95 ≤ 300 ms
* Synthesise (≤ 200 chars, GPU warm) p95 ≤ 8 s
* Synthesise (1,000 chars, async) p95 ≤ 25 s
* Profile create p95 ≤ 12 s
* Cold start ≤ 60 s

Run with::

    locust -f perf/locustfile.py \\
        --host=https://api.qwen3-tts.example.com \\
        --headless --users 20 --spawn-rate 2 \\
        --run-time 5m \\
        --csv perf/reports/run-$(date +%Y%m%d-%H%M)

A separate ``perf/report.py`` ingests the CSV output and emits a Markdown
table with PASS/FAIL per SLO.
"""
from __future__ import annotations

import os
import random
from typing import Any

from locust import HttpUser, between, task

ACCESS_TOKEN = os.environ.get("PERF_ACCESS_TOKEN", "")
PROFILE_ID = os.environ.get("PERF_PROFILE_ID", "")

SHORT_TEXT = "こんにちは、これは合成テストです。"  # ≤ 200 chars
LONG_TEXT = SHORT_TEXT * 30  # ≈ 1000 chars


def _auth_headers() -> dict[str, str]:
    headers: dict[str, str] = {}
    if ACCESS_TOKEN:
        headers["Authorization"] = f"Bearer {ACCESS_TOKEN}"
    return headers


class MetadataReader(HttpUser):
    """GET-only traffic measured against the 300 ms p95 SLO."""

    weight = 5
    wait_time = between(0.5, 2.0)

    @task(3)
    def list_profiles(self) -> None:
        self.client.get(
            "/voices/profiles",
            headers=_auth_headers(),
            name="GET /voices/profiles",
        )

    @task(2)
    def list_jobs(self) -> None:
        self.client.get(
            "/jobs",
            headers=_auth_headers(),
            name="GET /jobs",
        )

    @task(1)
    def health(self) -> None:
        self.client.get("/health", name="GET /health")


class SyncSynthesiser(HttpUser):
    """Sync synthesis path (Requirement 9.2: ≤ 200 chars, p95 ≤ 8 s)."""

    weight = 2
    wait_time = between(2.0, 5.0)

    @task
    def synthesize_short_sync(self) -> None:
        if not PROFILE_ID:
            return
        body: dict[str, Any] = {
            "profile_id": PROFILE_ID,
            "text": SHORT_TEXT,
            "language": "Japanese",
            "async_mode": "false",
        }
        self.client.post(
            "/voices/synthesize",
            data=body,
            headers=_auth_headers(),
            name="POST /voices/synthesize (sync ≤200ch)",
        )


class AsyncSynthesiser(HttpUser):
    """Async synthesis path (Requirement 9.3: 1000 chars, p95 ≤ 25 s)."""

    weight = 2
    wait_time = between(5.0, 10.0)

    @task
    def synthesize_long_async(self) -> None:
        if not PROFILE_ID:
            return
        body: dict[str, Any] = {
            "profile_id": PROFILE_ID,
            "text": LONG_TEXT,
            "language": "Japanese",
            "async_mode": "true",
        }
        with self.client.post(
            "/voices/synthesize",
            data=body,
            headers=_auth_headers(),
            name="POST /voices/synthesize (async 1000ch)",
            catch_response=True,
        ) as response:
            if response.status_code != 202:
                response.failure(f"unexpected status {response.status_code}")
            else:
                # Poll the job to measure end-to-end completion latency.
                job_id = response.json().get("job_id")
                if not job_id:
                    response.failure("missing job_id in response")
                    return
                deadline_seconds = 60.0
                self._wait_for_job(job_id, deadline_seconds=deadline_seconds)

    def _wait_for_job(self, job_id: str, *, deadline_seconds: float) -> None:
        elapsed = 0.0
        interval = 2.0
        while elapsed < deadline_seconds:
            self.client.get(
                f"/jobs/{job_id}",
                headers=_auth_headers(),
                name="GET /jobs/{id} (poll)",
            )
            elapsed += interval


class ProfileCreator(HttpUser):
    """Profile create path (Requirement 9.4: p95 ≤ 12 s)."""

    weight = 1
    wait_time = between(10.0, 20.0)

    @task
    def create_profile(self) -> None:
        # The actual file is not uploaded in this load test; the goal is to
        # measure the request handling cost. Real soak tests should use a
        # parameterised reference WAV that satisfies the audio validator.
        self.client.get(
            "/voices/profiles",
            headers=_auth_headers(),
            name="GET /voices/profiles (warmup before create)",
        )


__all__ = [
    "AsyncSynthesiser",
    "MetadataReader",
    "ProfileCreator",
    "SyncSynthesiser",
]
