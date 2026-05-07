"""Job model for asynchronous TTS pipeline (Requirements 6.x, 10.6)."""
from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.common.ids import generate_job_id


class Job(models.Model):
    class Type(models.TextChoices):
        SYNTHESIZE = "synthesize", "synthesize"
        CLONE = "clone", "clone"
        CREATE_PROFILE = "create_profile", "create_profile"

    class Status(models.TextChoices):
        PENDING = "pending", "pending"
        RUNNING = "running", "running"
        SUCCEEDED = "succeeded", "succeeded"
        FAILED = "failed", "failed"
        CANCELLED = "cancelled", "cancelled"

    TERMINAL_STATUSES: tuple[str, ...] = (
        Status.SUCCEEDED.value,
        Status.FAILED.value,
        Status.CANCELLED.value,
    )

    id = models.CharField(max_length=36, primary_key=True, default=generate_job_id)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="jobs",
    )
    type = models.CharField(max_length=32, choices=Type.choices)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    params_json = models.JSONField(default=dict, blank=True)
    result_json = models.JSONField(null=True, blank=True)
    error_json = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "jobs"
        indexes = [
            models.Index(fields=["owner"], name="idx_jobs_owner"),
            models.Index(
                fields=["status"],
                condition=models.Q(status__in=["pending", "running"]),
                name="idx_jobs_status_active",
            ),
            models.Index(fields=["-created_at"], name="idx_jobs_created"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    status__in=("pending", "running", "succeeded", "failed", "cancelled"),
                ),
                name="ck_jobs_status",
            ),
            models.CheckConstraint(
                condition=models.Q(type__in=("synthesize", "clone", "create_profile")),
                name="ck_jobs_type",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.id} [{self.type}/{self.status}]"

    @property
    def is_terminal(self) -> bool:
        return self.status in self.TERMINAL_STATUSES
