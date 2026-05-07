"""Root URL configuration."""
from __future__ import annotations

from django.http import HttpRequest, JsonResponse
from django.urls import include, path

from apps.jobs.views import InternalJobStatusView


def health(_request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("health", health, name="health"),
    path("auth/", include("apps.accounts.urls", namespace="accounts")),
    path("voices/", include("apps.voices.urls", namespace="voices")),
    path("", include("apps.jobs.urls", namespace="jobs")),
    # Internal worker callback. Authenticated via shared bearer token, not JWT.
    path(
        "internal/jobs/<str:job_id>/status",
        InternalJobStatusView.as_view(),
        name="internal-job-status",
    ),
]
