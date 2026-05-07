"""Integration tests for /jobs* endpoints (Requirements 6.x)."""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from django.urls import clear_url_caches
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tokens import issue_token_pair
from apps.jobs.models import Job
from apps.jobs.services import JobEvent


@pytest.fixture(autouse=True)
def _refresh_urls():
    clear_url_caches()
    yield
    clear_url_caches()


@pytest.fixture
def owner(db: None) -> User:
    return User.objects.create_user(email="o@x.com", oid="oid-o")


@pytest.fixture
def stranger(db: None) -> User:
    return User.objects.create_user(email="s@x.com", oid="oid-s")


@pytest.fixture
def admin(db: None) -> User:
    return User.objects.create_user(
        email="a@x.com", oid="oid-a", roles=["admin"]
    )


def _client_for(user: User) -> APIClient:
    pair = issue_token_pair(user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {pair.access_token}")
    return client


def _make_job(owner: User, **kwargs) -> Job:
    kwargs.setdefault("type", Job.Type.SYNTHESIZE)
    kwargs.setdefault("status", Job.Status.PENDING)
    return Job.objects.create(owner=owner, **kwargs)


# ---------------------------------------------------------------------------
# GET /jobs
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestJobList:
    def test_returns_only_owner_jobs(self, owner, stranger) -> None:
        a = _make_job(owner)
        _make_job(stranger)
        response = _client_for(owner).get("/jobs")
        assert response.status_code == 200
        ids = [j["id"] for j in response.json()]
        assert ids == [a.id]

    def test_unauthenticated_returns_401(self) -> None:
        response = APIClient().get("/jobs")
        assert response.status_code == 401


# ---------------------------------------------------------------------------
# GET /jobs/{id}
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestJobDetail:
    def test_owner_can_fetch_their_job(self, owner) -> None:
        job = _make_job(owner)
        response = _client_for(owner).get(f"/jobs/{job.id}")
        assert response.status_code == 200
        body = response.json()
        assert body["id"] == job.id
        assert body["status"] == "pending"
        assert "progress" in body
        assert "params_json" in body

    def test_other_user_returns_403(self, owner, stranger) -> None:
        job = _make_job(owner)
        response = _client_for(stranger).get(f"/jobs/{job.id}")
        assert response.status_code == 403

    def test_unknown_returns_404(self, owner) -> None:
        response = _client_for(owner).get("/jobs/job_unknown")
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# POST /jobs/{id}/cancel
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestJobCancel:
    def test_pending_job_cancelled_returns_200(self, owner) -> None:
        job = _make_job(owner)
        response = _client_for(owner).post(f"/jobs/{job.id}/cancel")
        assert response.status_code == 200
        job.refresh_from_db()
        assert job.status == Job.Status.CANCELLED

    def test_terminal_job_returns_409(self, owner) -> None:
        job = _make_job(owner, status=Job.Status.SUCCEEDED)
        response = _client_for(owner).post(f"/jobs/{job.id}/cancel")
        assert response.status_code == 409
        assert response.json()["code"] == "JOB_ALREADY_FINISHED"

    def test_other_user_returns_403(self, owner, stranger) -> None:
        job = _make_job(owner)
        response = _client_for(stranger).post(f"/jobs/{job.id}/cancel")
        assert response.status_code == 403


# ---------------------------------------------------------------------------
# GET /jobs/{id}/stream
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestJobStream:
    def test_stranger_returns_403_before_streaming(self, owner, stranger) -> None:
        job = _make_job(owner)
        response = _client_for(stranger).get(f"/jobs/{job.id}/stream")
        assert response.status_code == 403

    def test_authorised_owner_receives_sse_events(self, owner) -> None:
        job = _make_job(owner, status=Job.Status.RUNNING)

        def _fake_stream(self, *, job_id, user, **_kwargs):
            yield JobEvent(
                event="status",
                data={"job_id": job_id, "status": "running"},
            )
            yield JobEvent(
                event="done",
                data={"job_id": job_id, "result": {"x": 1}},
            )

        with patch(
            "apps.jobs.services.JobService.stream_job_events", _fake_stream
        ):
            response = _client_for(owner).get(f"/jobs/{job.id}/stream")
            # The streaming body is generated lazily; consume inside the
            # patch context so the fake (not the real impl) runs.
            body = b"".join(response.streaming_content).decode("utf-8")
        assert response.status_code == 200
        assert response["Content-Type"].startswith("text/event-stream")
        # Two events serialized in SSE wire format.
        assert "event: status" in body
        assert "event: done" in body
        # Last event's data is JSON-decodable and carries the result.
        data_lines = [
            json.loads(line[len("data: ") :])
            for line in body.splitlines()
            if line.startswith("data: ")
        ]
        assert data_lines[-1] == {"job_id": job.id, "result": {"x": 1}}


# ---------------------------------------------------------------------------
# POST /internal/jobs/{id}/status
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestInternalJobStatusCallback:
    @pytest.fixture(autouse=True)
    def _set_callback_token(self, settings):
        settings.INFERENCE_CALLBACK_TOKEN = "shared-token-123"

    def test_running_callback_updates_job(self, owner) -> None:
        job = _make_job(owner, status=Job.Status.PENDING)
        response = APIClient().post(
            f"/internal/jobs/{job.id}/status",
            data={"status": "running"},
            format="json",
            HTTP_AUTHORIZATION="Bearer shared-token-123",
        )
        assert response.status_code == 200
        job.refresh_from_db()
        assert job.status == Job.Status.RUNNING
        assert job.started_at is not None

    def test_succeeded_callback_records_result(self, owner) -> None:
        job = _make_job(owner, status=Job.Status.RUNNING)
        response = APIClient().post(
            f"/internal/jobs/{job.id}/status",
            data={
                "status": "succeeded",
                "result": {"output_blob_path": "outputs/u/x.wav"},
            },
            format="json",
            HTTP_AUTHORIZATION="Bearer shared-token-123",
        )
        assert response.status_code == 200
        job.refresh_from_db()
        assert job.status == Job.Status.SUCCEEDED
        assert job.result_json == {"output_blob_path": "outputs/u/x.wav"}

    def test_missing_token_returns_401(self, owner) -> None:
        job = _make_job(owner)
        response = APIClient().post(
            f"/internal/jobs/{job.id}/status",
            data={"status": "running"},
            format="json",
        )
        assert response.status_code == 401

    def test_invalid_token_returns_401(self, owner) -> None:
        job = _make_job(owner)
        response = APIClient().post(
            f"/internal/jobs/{job.id}/status",
            data={"status": "running"},
            format="json",
            HTTP_AUTHORIZATION="Bearer wrong-token",
        )
        assert response.status_code == 401

    def test_invalid_transition_returns_409(self, owner) -> None:
        job = _make_job(owner, status=Job.Status.SUCCEEDED)
        response = APIClient().post(
            f"/internal/jobs/{job.id}/status",
            data={"status": "running"},
            format="json",
            HTTP_AUTHORIZATION="Bearer shared-token-123",
        )
        assert response.status_code == 409
        assert response.json()["code"] == "JOB_ALREADY_FINISHED"
