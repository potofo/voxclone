"""DRF serializers for the jobs app."""
from __future__ import annotations

from rest_framework import serializers

from apps.jobs.models import Job


class JobListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Job
        fields = ("id", "type", "status", "created_at")
        read_only_fields = fields


class JobDetailSerializer(serializers.ModelSerializer):
    progress = serializers.SerializerMethodField()

    class Meta:
        model = Job
        fields = (
            "id",
            "type",
            "status",
            "progress",
            "created_at",
            "started_at",
            "finished_at",
            "params_json",
            "result_json",
            "error_json",
        )
        read_only_fields = fields

    def get_progress(self, obj: Job) -> float | None:
        params = obj.params_json or {}
        progress = params.get("progress")
        return float(progress) if progress is not None else None


class WorkerCallbackSerializer(serializers.Serializer):
    """Inbound payload from the inference worker (Requirements 4.2, 6.7)."""

    status = serializers.ChoiceField(
        choices=("running", "succeeded", "failed", "cancelled")
    )
    progress = serializers.FloatField(required=False, allow_null=True)
    result = serializers.JSONField(required=False)
    error = serializers.JSONField(required=False)
