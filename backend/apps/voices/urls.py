"""URL configuration for the voices app."""
from __future__ import annotations

from django.urls import path

from apps.voices.views import (
    VoiceCloneView,
    VoiceProfileDetailView,
    VoiceProfileDownloadView,
    VoiceProfileListCreateView,
    VoiceProfileUploadView,
    VoiceSynthesizeView,
)

app_name = "voices"

urlpatterns = [
    path("profiles", VoiceProfileListCreateView.as_view(), name="profile-list-create"),
    path(
        "profiles/upload",
        VoiceProfileUploadView.as_view(),
        name="profile-upload",
    ),
    path(
        "profiles/<str:profile_id>",
        VoiceProfileDetailView.as_view(),
        name="profile-detail",
    ),
    path(
        "profiles/<str:profile_id>/download",
        VoiceProfileDownloadView.as_view(),
        name="profile-download",
    ),
    path("synthesize", VoiceSynthesizeView.as_view(), name="synthesize"),
    path("clone", VoiceCloneView.as_view(), name="clone"),
]
