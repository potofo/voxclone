"""Tests for Job model and lifecycle invariants (Requirements 6.5, 6.7, 10.6)."""
from __future__ import annotations

import pytest

from apps.accounts.models import User
from apps.common.ids import is_job_id
from apps.jobs.models import Job


@pytest.fixture
def owner(db: None) -> User:
    return User.objects.create_user(email="owner@example.com", oid="owner-oid")


@pytest.mark.django_db
class TestJobCreation:
    def test_default_status_is_pending(self, owner: User) -> None:
        job = Job.objects.create(owner=owner, type=Job.Type.SYNTHESIZE)
        assert job.status == Job.Status.PENDING

    def test_default_id_is_prefixed_ulid(self, owner: User) -> None:
        job = Job.objects.create(owner=owner, type=Job.Type.SYNTHESIZE)
        assert is_job_id(job.id)

    def test_params_json_default_is_dict(self, owner: User) -> None:
        job = Job.objects.create(owner=owner, type=Job.Type.SYNTHESIZE)
        assert job.params_json == {}


@pytest.mark.django_db
class TestJobTerminalStates:
    @pytest.mark.parametrize(
        "status",
        [Job.Status.SUCCEEDED, Job.Status.FAILED, Job.Status.CANCELLED],
    )
    def test_terminal_statuses_flagged(self, owner: User, status: str) -> None:
        job = Job.objects.create(owner=owner, type=Job.Type.SYNTHESIZE, status=status)
        assert job.is_terminal

    @pytest.mark.parametrize("status", [Job.Status.PENDING, Job.Status.RUNNING])
    def test_active_statuses_are_not_terminal(self, owner: User, status: str) -> None:
        job = Job.objects.create(owner=owner, type=Job.Type.CLONE, status=status)
        assert not job.is_terminal


@pytest.mark.django_db
class TestJobTypes:
    @pytest.mark.parametrize(
        "job_type",
        [Job.Type.SYNTHESIZE, Job.Type.CLONE, Job.Type.CREATE_PROFILE],
    )
    def test_all_design_types_accepted(self, owner: User, job_type: str) -> None:
        job = Job.objects.create(owner=owner, type=job_type)
        assert job.type == job_type
