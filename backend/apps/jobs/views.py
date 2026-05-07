"""DRF views for the jobs app (Requirements 6.x)."""
from __future__ import annotations

import json

from django.conf import settings
from django.http import StreamingHttpResponse
from rest_framework import status as drf_status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.throttling import UserScopedRateThrottle
from apps.jobs.serializers import (
    JobDetailSerializer,
    JobListSerializer,
    WorkerCallbackSerializer,
)
from apps.jobs.services import JobEvent, JobService, apply_worker_callback

# ---------------------------------------------------------------------------
# Service factory
# ---------------------------------------------------------------------------

def get_job_service() -> JobService:
    return JobService()


# ---------------------------------------------------------------------------
# Public job endpoints
# ---------------------------------------------------------------------------

class JobListView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [UserScopedRateThrottle]

    def get(self, request: Request) -> Response:
        jobs = get_job_service().list_for_owner(request.user)
        return Response(JobListSerializer(jobs, many=True).data)


class JobDetailView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [UserScopedRateThrottle]

    def get(self, request: Request, job_id: str) -> Response:
        job = get_job_service().get_for_user(job_id=job_id, user=request.user)
        return Response(JobDetailSerializer(job).data)


class JobCancelView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [UserScopedRateThrottle]

    def post(self, request: Request, job_id: str) -> Response:
        job = get_job_service().cancel_job(job_id=job_id, user=request.user)
        return Response(JobDetailSerializer(job).data, status=drf_status.HTTP_200_OK)


class JobStreamView(APIView):
    """SSE stream of job state changes (Requirements 6.3)."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [UserScopedRateThrottle]

    def get(self, request: Request, job_id: str) -> StreamingHttpResponse:
        service = get_job_service()
        # Trigger the permission check up-front so a 403/404 is returned with
        # a normal Problem Details response instead of mid-stream.
        service.get_for_user(job_id=job_id, user=request.user)

        def _to_sse(event: JobEvent) -> bytes:
            payload = json.dumps(event.data, ensure_ascii=False)
            return f"event: {event.event}\ndata: {payload}\n\n".encode()

        def _generate():
            for event in service.stream_job_events(
                job_id=job_id, user=request.user
            ):
                yield _to_sse(event)

        response = StreamingHttpResponse(
            _generate(), content_type="text/event-stream"
        )
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response


# ---------------------------------------------------------------------------
# Internal worker callback
# ---------------------------------------------------------------------------

def _verify_internal_token(request: Request) -> None:
    expected = getattr(settings, "INFERENCE_CALLBACK_TOKEN", None)
    if not expected:
        # Misconfigured environments are treated as 401 to fail loud rather
        # than accepting unauthenticated callbacks.
        raise AuthenticationFailed(
            "INFERENCE_CALLBACK_TOKEN is not configured on the server"
        )
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        raise AuthenticationFailed("missing Bearer token")
    if header.removeprefix("Bearer ").strip() != expected:
        raise AuthenticationFailed("invalid callback token")


class InternalJobStatusView(APIView):
    """``POST /internal/jobs/{id}/status`` — worker callback (Requirements 4.2, 6.7)."""

    authentication_classes: list = []  # custom token check; no DRF auth class needed
    permission_classes = [AllowAny]

    def post(self, request: Request, job_id: str) -> Response:
        _verify_internal_token(request)
        serializer = WorkerCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        job = apply_worker_callback(
            job_id=job_id,
            status=serializer.validated_data["status"],
            progress=serializer.validated_data.get("progress"),
            result=serializer.validated_data.get("result"),
            error=serializer.validated_data.get("error"),
        )
        return Response(JobDetailSerializer(job).data, status=drf_status.HTTP_200_OK)


__all__ = [
    "InternalJobStatusView",
    "JobCancelView",
    "JobDetailView",
    "JobListView",
    "JobStreamView",
    "get_job_service",
]
