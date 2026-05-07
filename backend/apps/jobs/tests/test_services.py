"""Tests for JobService (Requirements 6.x)."""
from __future__ import annotations

import pytest

from apps.accounts.models import User
from apps.common.errors import ErrorCode, ProblemDetailException
from apps.jobs.models import Job
from apps.jobs.services import JobService, apply_worker_callback


@pytest.fixture
def owner(db: None) -> User:
    return User.objects.create_user(email="o@x.com", oid="oid-o")


@pytest.fixture
def stranger(db: None) -> User:
    return User.objects.create_user(email="s@x.com", oid="oid-s")


@pytest.fixture
def admin(db: None) -> User:
    return User.objects.create_user(email="a@x.com", oid="oid-a", roles=["admin"])


@pytest.fixture
def service() -> JobService:
    return JobService()


def _make_job(owner: User, *, status: str = Job.Status.PENDING) -> Job:
    return Job.objects.create(owner=owner, type=Job.Type.SYNTHESIZE, status=status)


# ---------------------------------------------------------------------------
# list / get
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestListAndGet:
    def test_list_returns_only_caller_jobs_in_descending_order(
        self, service: JobService, owner: User, stranger: User
    ) -> None:
        import time

        first = _make_job(owner)
        time.sleep(0.002)  # ms-level gap so ULIDs/created_at differ deterministically
        second = _make_job(owner)
        _make_job(stranger)
        result = list(service.list_for_owner(owner))
        assert [j.id for j in result] == [second.id, first.id]

    def test_get_owner_returns_job(self, service, owner) -> None:
        job = _make_job(owner)
        assert service.get_for_user(job_id=job.id, user=owner).id == job.id

    def test_unknown_id_raises_404(self, service, owner) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            service.get_for_user(job_id="job_unknown", user=owner)
        assert excinfo.value.code is ErrorCode.NOT_FOUND

    def test_other_user_raises_403(self, service, owner, stranger) -> None:
        job = _make_job(owner)
        with pytest.raises(ProblemDetailException) as excinfo:
            service.get_for_user(job_id=job.id, user=stranger)
        assert excinfo.value.code is ErrorCode.FORBIDDEN

    def test_admin_can_access_other_users_job(
        self, service, owner, admin
    ) -> None:
        job = _make_job(owner)
        assert service.get_for_user(job_id=job.id, user=admin).id == job.id


# ---------------------------------------------------------------------------
# cancel_job
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCancelJob:
    def test_pending_job_can_be_cancelled(self, service, owner) -> None:
        job = _make_job(owner, status=Job.Status.PENDING)
        cancelled = service.cancel_job(job_id=job.id, user=owner)
        assert cancelled.status == Job.Status.CANCELLED
        assert cancelled.finished_at is not None

    def test_running_job_can_be_cancelled(self, service, owner) -> None:
        job = _make_job(owner, status=Job.Status.RUNNING)
        cancelled = service.cancel_job(job_id=job.id, user=owner)
        assert cancelled.status == Job.Status.CANCELLED

    @pytest.mark.parametrize(
        "terminal", [Job.Status.SUCCEEDED, Job.Status.FAILED, Job.Status.CANCELLED]
    )
    def test_terminal_job_returns_409(
        self, service, owner, terminal: str
    ) -> None:
        job = _make_job(owner, status=terminal)
        with pytest.raises(ProblemDetailException) as excinfo:
            service.cancel_job(job_id=job.id, user=owner)
        assert excinfo.value.code is ErrorCode.JOB_ALREADY_FINISHED

    def test_other_users_cancel_returns_403(self, service, owner, stranger) -> None:
        job = _make_job(owner)
        with pytest.raises(ProblemDetailException) as excinfo:
            service.cancel_job(job_id=job.id, user=stranger)
        assert excinfo.value.code is ErrorCode.FORBIDDEN


# ---------------------------------------------------------------------------
# stream_job_events
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestStreamJobEvents:
    def test_emits_status_then_done_when_job_succeeds(
        self, service, owner
    ) -> None:
        job = _make_job(owner, status=Job.Status.PENDING)
        # Drive the stream by mutating the job between yields.
        statuses = iter([Job.Status.PENDING, Job.Status.RUNNING, Job.Status.SUCCEEDED])

        def _sleep(_seconds: float) -> None:
            try:
                next_status = next(statuses)
            except StopIteration:
                return
            job.status = next_status
            if next_status == Job.Status.SUCCEEDED:
                job.result_json = {"output_blob_path": "outputs/u/1.wav"}
            job.save()

        events = list(
            service.stream_job_events(
                job_id=job.id,
                user=owner,
                poll_interval=0.0,
                clock=lambda: 0.0,
                sleep=_sleep,
            )
        )
        names = [e.event for e in events]
        assert names == ["status", "status", "status", "done"]
        # Final 'done' carries the result payload.
        assert events[-1].data["result"]["output_blob_path"] == "outputs/u/1.wav"

    def test_emits_error_when_job_fails(self, service, owner) -> None:
        job = _make_job(owner, status=Job.Status.PENDING)

        def _sleep(_seconds: float) -> None:
            job.status = Job.Status.FAILED
            job.error_json = {"code": "INFERENCE_TIMEOUT", "detail": "too long"}
            job.save()

        events = list(
            service.stream_job_events(
                job_id=job.id,
                user=owner,
                poll_interval=0.0,
                clock=lambda: 0.0,
                sleep=_sleep,
            )
        )
        # Last event is an error; data carries the worker's error payload.
        assert events[-1].event == "error"
        assert events[-1].data["error"]["code"] == "INFERENCE_TIMEOUT"

    def test_other_users_stream_raises_forbidden(
        self, service, owner, stranger
    ) -> None:
        job = _make_job(owner)
        with pytest.raises(ProblemDetailException) as excinfo:
            list(
                service.stream_job_events(
                    job_id=job.id,
                    user=stranger,
                    poll_interval=0.0,
                    clock=lambda: 0.0,
                    sleep=lambda _s: None,
                )
            )
        assert excinfo.value.code is ErrorCode.FORBIDDEN


# ---------------------------------------------------------------------------
# apply_worker_callback - state machine
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestApplyWorkerCallback:
    def test_pending_to_running_sets_started_at(self, owner) -> None:
        job = _make_job(owner, status=Job.Status.PENDING)
        updated = apply_worker_callback(job_id=job.id, status="running")
        assert updated.status == Job.Status.RUNNING
        assert updated.started_at is not None

    def test_running_to_succeeded_records_result_and_finished_at(
        self, owner
    ) -> None:
        job = _make_job(owner, status=Job.Status.RUNNING)
        updated = apply_worker_callback(
            job_id=job.id,
            status="succeeded",
            result={"output_blob_path": "outputs/u/x.wav"},
        )
        assert updated.status == Job.Status.SUCCEEDED
        assert updated.result_json == {"output_blob_path": "outputs/u/x.wav"}
        assert updated.finished_at is not None

    def test_failed_with_error_payload(self, owner) -> None:
        job = _make_job(owner, status=Job.Status.RUNNING)
        updated = apply_worker_callback(
            job_id=job.id,
            status="failed",
            error={"code": "INFERENCE_TIMEOUT", "detail": "exceeded budget"},
        )
        assert updated.status == Job.Status.FAILED
        assert updated.error_json["code"] == "INFERENCE_TIMEOUT"

    def test_invalid_transition_raises_409(self, owner) -> None:
        job = _make_job(owner, status=Job.Status.SUCCEEDED)
        with pytest.raises(ProblemDetailException) as excinfo:
            apply_worker_callback(job_id=job.id, status="running")
        assert excinfo.value.code is ErrorCode.JOB_ALREADY_FINISHED

    def test_unknown_job_raises_not_found(self) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            apply_worker_callback(job_id="job_unknown", status="running")
        assert excinfo.value.code is ErrorCode.NOT_FOUND

    def test_progress_clamped_to_unit_interval(self, owner) -> None:
        job = _make_job(owner, status=Job.Status.RUNNING)
        updated = apply_worker_callback(
            job_id=job.id, status="running", progress=2.5
        )
        assert updated.params_json["progress"] == 1.0
