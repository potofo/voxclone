"""DRF views for the voices app (Requirements 1.1, 2.1, 5.1-5.4)."""
from __future__ import annotations

from django.conf import settings
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from apps.common.service_bus import JobQueueSender
from apps.common.storage import BlobStorageClient
from apps.common.throttling import SynthesisRateThrottle, UserScopedRateThrottle
from apps.voices.serializers import (
    CloneRequestSerializer,
    CreateFromAudioRequestSerializer,
    SynthesizeRequestSerializer,
    UploadPtRequestSerializer,
    VoiceProfileSerializer,
    VoiceProfileWithUrlSerializer,
)
from apps.voices.services import VoiceProfileService
from apps.voices.synthesis import SynthesisResult, SynthesisService

# ---------------------------------------------------------------------------
# Service factory (patchable from tests)
# ---------------------------------------------------------------------------

def get_voice_profile_service() -> VoiceProfileService:
    """Construct a service wired to real Azure clients.

    Tests monkey-patch this symbol to inject in-memory fakes.
    """
    return VoiceProfileService(
        storage=BlobStorageClient.from_settings(settings),
        queue=JobQueueSender.from_settings(settings),
    )


def get_synthesis_service() -> SynthesisService:
    profile_service = get_voice_profile_service()
    return SynthesisService(
        profile_service=profile_service,
        storage=BlobStorageClient.from_settings(settings),
        queue=JobQueueSender.from_settings(settings),
    )


def _synthesis_response(result: SynthesisResult) -> tuple[dict, int]:
    body = {
        "job_id": result.job.id,
        "status_url": f"/jobs/{result.job.id}",
        "stream_url": f"/jobs/{result.job.id}/stream",
        "status": result.job.status,
    }
    if result.sas_url is not None:
        body["sas_url"] = result.sas_url
        body["expires_in_minutes"] = 60
        return body, status.HTTP_200_OK
    return body, status.HTTP_202_ACCEPTED


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _serialize_with_sas(
    service: VoiceProfileService,
    profile,
    *,
    job_id: str | None = None,
) -> dict:
    sas_url = service.generate_sas_url(profile)
    payload = VoiceProfileWithUrlSerializer(profile).data
    payload["sas_url"] = sas_url
    if job_id is not None:
        payload["job_id"] = job_id
        payload["status_url"] = f"/jobs/{job_id}"
    return payload


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

class VoiceProfileListCreateView(APIView):
    """``GET /voices/profiles`` and ``POST /voices/profiles`` (F-01, F-05)."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get_throttles(self) -> list[UserRateThrottle]:
        if self.request.method == "POST":
            return [SynthesisRateThrottle()]
        return [UserScopedRateThrottle()]

    def get(self, request: Request) -> Response:
        service = get_voice_profile_service()
        profiles = service.list_for_owner(request.user)
        data = VoiceProfileSerializer(profiles, many=True).data
        return Response(data, status=status.HTTP_200_OK)

    def post(self, request: Request) -> Response:
        serializer = CreateFromAudioRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ref_audio_file = serializer.validated_data["ref_audio"]
        service = get_voice_profile_service()
        profile, job = service.create_from_audio(
            owner=request.user,
            ref_audio=ref_audio_file.read(),
            ref_audio_filename=ref_audio_file.name,
            ref_audio_content_type=getattr(ref_audio_file, "content_type", None),
            ref_text=serializer.validated_data.get("ref_text") or None,
            x_vector_only=serializer.validated_data["x_vector_only"],
            name=serializer.validated_data.get("name") or None,
        )
        body = _serialize_with_sas(service, profile, job_id=job.id)
        return Response(body, status=status.HTTP_201_CREATED)


class VoiceProfileUploadView(APIView):
    """``POST /voices/profiles/upload`` (F-02)."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [SynthesisRateThrottle]

    def post(self, request: Request) -> Response:
        serializer = UploadPtRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pt_file = serializer.validated_data["pt_file"]
        service = get_voice_profile_service()
        profile = service.upload_pt_file(
            owner=request.user,
            pt_data=pt_file.read(),
            name=serializer.validated_data.get("name") or None,
        )
        body = _serialize_with_sas(service, profile)
        return Response(body, status=status.HTTP_201_CREATED)


class VoiceProfileDetailView(APIView):
    """``GET /voices/profiles/{id}`` and ``DELETE /voices/profiles/{id}`` (F-05)."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [UserScopedRateThrottle]

    def get(self, request: Request, profile_id: str) -> Response:
        service = get_voice_profile_service()
        profile = service.get_for_owner(profile_id=profile_id, user=request.user)
        return Response(
            VoiceProfileSerializer(profile).data, status=status.HTTP_200_OK
        )

    def delete(self, request: Request, profile_id: str) -> Response:
        service = get_voice_profile_service()
        service.logical_delete(profile_id=profile_id, user=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class VoiceProfileDownloadView(APIView):
    """``GET /voices/profiles/{id}/download`` (F-05)."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [UserScopedRateThrottle]

    def get(self, request: Request, profile_id: str) -> Response:
        service = get_voice_profile_service()
        profile = service.get_for_owner(profile_id=profile_id, user=request.user)
        sas_url = service.generate_sas_url(profile)
        return Response(
            {"sas_url": sas_url, "expires_in_minutes": 60},
            status=status.HTTP_200_OK,
        )


class VoiceSynthesizeView(APIView):
    """``POST /voices/synthesize`` (F-03)."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [SynthesisRateThrottle]

    def post(self, request: Request) -> Response:
        serializer = SynthesizeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        service = get_synthesis_service()
        result = service.synthesize(
            owner=request.user,
            profile_id=serializer.validated_data["profile_id"],
            text=serializer.validated_data["text"],
            language=serializer.validated_data["language"],
            async_mode=serializer.validated_data["async_mode"],
        )
        body, http_status = _synthesis_response(result)
        return Response(body, status=http_status)


class VoiceCloneView(APIView):
    """``POST /voices/clone`` (F-04)."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [SynthesisRateThrottle]

    def post(self, request: Request) -> Response:
        serializer = CloneRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ref_audio_file = serializer.validated_data["ref_audio"]
        service = get_synthesis_service()
        result = service.clone(
            owner=request.user,
            ref_audio=ref_audio_file.read(),
            ref_audio_filename=ref_audio_file.name,
            ref_audio_content_type=getattr(ref_audio_file, "content_type", None),
            ref_text=serializer.validated_data.get("ref_text") or None,
            text=serializer.validated_data["text"],
            language=serializer.validated_data["language"],
            x_vector_only=serializer.validated_data["x_vector_only"],
            async_mode=serializer.validated_data["async_mode"],
        )
        body, http_status = _synthesis_response(result)
        return Response(body, status=http_status)


__all__ = [
    "VoiceCloneView",
    "VoiceProfileDetailView",
    "VoiceProfileDownloadView",
    "VoiceProfileListCreateView",
    "VoiceProfileUploadView",
    "VoiceSynthesizeView",
    "get_synthesis_service",
    "get_voice_profile_service",
]
