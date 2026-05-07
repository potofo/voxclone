"""Job management service (Requirements 6.x)."""
from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from django.db.models import QuerySet
from django.utils import timezone

from apps.accounts.models import User
from apps.common.errors import ErrorCode, ProblemDetailException
from apps.common.permissions import log_admin_access
from apps.jobs.models import Job


@dataclass(frozen=True)
class JobEvent:
    """SSE-friendly event payload."""

    event: str  # "status" | "done" | "error"
    data: dict[str, Any]


class JobService:
    def list_for_owner(self, owner: User) -> QuerySet[Job]:
        return Job.objects.filter(owner=owner).order_by("-created_at")

    def get_for_user(self, *, job_id: str, user: User) -> Job:
        try:
            job = Job.objects.get(pk=job_id)
        except Job.DoesNotExist as exc:
            raise ProblemDetailException(
                ErrorCode.NOT_FOUND, f"job not found: {job_id}"
            ) from exc
        if job.owner_id == user.id:
            return job
        if user.is_admin:
            log_admin_access(
                user=user,
                method="GET",
                path=f"/jobs/{job_id}",
                target_id=job_id,
                owner_id=str(job.owner_id),
            )
            return job
        raise ProblemDetailException(
            ErrorCode.FORBIDDEN, f"job {job_id} is not accessible to this user"
        )

    def cancel_job(self, *, job_id: str, user: User) -> Job:
        job = self.get_for_user(job_id=job_id, user=user)
        if job.is_terminal:
            raise ProblemDetailException(
                ErrorCode.JOB_ALREADY_FINISHED,
                f"job {job_id} is already in terminal state {job.status}",
            )
        job.status = Job.Status.CANCELLED
        job.finished_at = timezone.now()
        job.save(update_fields=["status", "finished_at"])
        return job

    def stream_job_events(
        self,
        *,
        job_id: str,
        user: User,
        poll_interval: float = 1.0,
        max_seconds: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> Iterator[JobEvent]:
        """Yield ``status`` / ``done`` / ``error`` events until terminal.

        Designed for the SSE endpoint. Polls the DB at ``poll_interval`` and
        emits one event per state change. Terminates with ``done`` (success)
        or ``error`` (failure) once the job reaches a terminal state.
        """
        # Initial permission check - same rules as get_for_user.
        job = self.get_for_user(job_id=job_id, user=user)
        last_status = None
        deadline = clock() + max_seconds
        while True:
            job.refresh_from_db()
            if job.status != last_status:
                yield JobEvent(
                    event="status",
                    data={
                        "job_id": job.id,
                        "status": job.status,
                        "started_at": _iso(job.started_at),
                        "finished_at": _iso(job.finished_at),
                    },
                )
                last_status = job.status
            if job.status == Job.Status.SUCCEEDED:
                yield JobEvent(
                    event="done",
                    data={
                        "job_id": job.id,
                        "result": job.result_json or {},
                    },
                )
                return
            if job.status in (Job.Status.FAILED, Job.Status.CANCELLED):
                yield JobEvent(
                    event="error",
                    data={
                        "job_id": job.id,
                        "status": job.status,
                        "error": job.error_json or {},
                    },
                )
                return
            if clock() >= deadline:
                yield JobEvent(
                    event="error",
                    data={
                        "job_id": job.id,
                        "status": job.status,
                        "error": {
                            "code": "INFERENCE_TIMEOUT",
                            "detail": "stream timed out before job finished",
                        },
                    },
                )
                return
            sleep(poll_interval)


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


# ---------------------------------------------------------------------------
# Internal worker callback application logic
# ---------------------------------------------------------------------------

_VALID_TRANSITIONS: dict[str, frozenset[str]] = {
    Job.Status.PENDING: frozenset({"running", "succeeded", "failed", "cancelled"}),
    Job.Status.RUNNING: frozenset({"succeeded", "failed", "cancelled"}),
    # Terminal states do not transition.
}


def apply_worker_callback(
    *,
    job_id: str,
    status: str,
    result: dict[str, Any] | None = None,
    error: dict[str, Any] | None = None,
    progress: float | None = None,
) -> Job:
    """Apply a status callback from the inference worker (Requirements 4.2, 6.7).

    Enforces the documented state machine: ``pending → running → succeeded``
    (or ``failed`` / ``cancelled``). Out-of-order updates are rejected as
    invalid transitions so a flaky worker cannot resurrect a cancelled job.
    """
    try:
        job = Job.objects.get(pk=job_id)
    except Job.DoesNotExist as exc:
        raise ProblemDetailException(
            ErrorCode.NOT_FOUND, f"job not found: {job_id}"
        ) from exc

    allowed = _VALID_TRANSITIONS.get(job.status, frozenset())
    if status not in allowed and status != job.status:
        raise ProblemDetailException(
            ErrorCode.JOB_ALREADY_FINISHED,
            f"invalid transition {job.status} → {status} for job {job_id}",
        )

    update_fields: list[str] = []
    now = timezone.now()
    if status == Job.Status.RUNNING and job.started_at is None:
        job.started_at = now
        update_fields.append("started_at")
    if status in (Job.Status.SUCCEEDED, Job.Status.FAILED, Job.Status.CANCELLED):
        job.finished_at = now
        update_fields.append("finished_at")
    if job.status != status:
        job.status = status
        update_fields.append("status")
    if result is not None:
        job.result_json = result
        update_fields.append("result_json")
    if error is not None:
        job.error_json = error
        update_fields.append("error_json")
    if progress is not None:
        params = dict(job.params_json or {})
        params["progress"] = max(0.0, min(1.0, float(progress)))
        job.params_json = params
        update_fields.append("params_json")
    if update_fields:
        job.save(update_fields=list(dict.fromkeys(update_fields)))
    return job


__all__ = [
    "JobEvent",
    "JobService",
    "apply_worker_callback",
]
