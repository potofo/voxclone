"""URL configuration for the jobs app.

Jobs URLs are mounted at the root (``/jobs``) without a trailing slash, per
design.md. We expose the list URL as ``/jobs`` and the detail / cancel /
stream URLs as ``/jobs/<id>...`` from a single include.
"""
from __future__ import annotations

from django.urls import path

from apps.jobs.views import (
    JobCancelView,
    JobDetailView,
    JobListView,
    JobStreamView,
)

app_name = "jobs"

urlpatterns = [
    path("jobs", JobListView.as_view(), name="job-list"),
    path("jobs/<str:job_id>", JobDetailView.as_view(), name="job-detail"),
    path("jobs/<str:job_id>/cancel", JobCancelView.as_view(), name="job-cancel"),
    path("jobs/<str:job_id>/stream", JobStreamView.as_view(), name="job-stream"),
]
