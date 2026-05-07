"""Consolidated security verification suite (Task 10.4 / Requirements 7.6-8.4).

Exercises the rejection paths the design declares load-bearing:

* File upload defence (extension, MIME, magic bytes, size).
* ``.pt`` weights-only enforcement.
* Rate limiting (Throttled → 429 + Retry-After).
* JWT lifetime / signature failures → 401.
* Ownership boundaries → 403.
* External-URL allowlist (only inputs from approved hosts/scenarios).

Most of the underlying behaviour is already verified by the focused unit
tests next to each module; this suite is the integration check that the
guarantees still hold *together* in a single configuration.
"""
from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

import jwt as pyjwt
import pytest
import torch
from django.conf import settings
from django.urls import clear_url_caches
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tokens import issue_token_pair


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


def _client(user: User) -> APIClient:
    pair = issue_token_pair(user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {pair.access_token}")
    return client


def _wav_bytes(extra: int = 1024) -> bytes:
    return b"RIFF" + (extra + 36).to_bytes(4, "little") + b"WAVE" + b"\x00" * extra


def _serialize_pt() -> bytes:
    buffer = io.BytesIO()
    torch.save(
        {
            "items": [
                {
                    "ref_code": torch.zeros(1, dtype=torch.float32),
                    "ref_spk_embedding": torch.zeros(192, dtype=torch.float32),
                }
            ]
        },
        buffer,
    )
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# A. File upload defence
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestUploadDefence:
    def test_audio_validator_rejects_renamed_zip_as_wav(self, owner) -> None:
        from apps.common.errors import ErrorCode, ProblemDetailException
        from apps.common.validators.audio import validate_audio_file

        with pytest.raises(ProblemDetailException) as excinfo:
            validate_audio_file(
                b"PK\x03\x04binary", filename="malicious.wav"
            )
        assert excinfo.value.code is ErrorCode.INVALID_AUDIO_FORMAT

    def test_audio_validator_rejects_oversized_payload(self) -> None:
        from apps.common.errors import ErrorCode, ProblemDetailException
        from apps.common.validators.audio import (
            MAX_AUDIO_SIZE_BYTES,
            validate_audio_file,
        )

        oversize = _wav_bytes(MAX_AUDIO_SIZE_BYTES + 1)
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_audio_file(oversize, filename="big.wav")
        assert excinfo.value.code is ErrorCode.PAYLOAD_TOO_LARGE
        assert excinfo.value.extra == {"max_bytes": MAX_AUDIO_SIZE_BYTES}

    def test_pt_validator_blocks_malicious_pickle(self) -> None:
        import pickle

        from apps.common.errors import ErrorCode, ProblemDetailException
        from apps.common.validators.pt_file import validate_pt_structure

        class _Boom:
            def __reduce__(self):
                import os

                return (os.system, ("echo pwned",))

        malicious = pickle.dumps({"items": [_Boom()]})
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_pt_structure(malicious)
        assert excinfo.value.code is ErrorCode.INVALID_PROFILE_FORMAT

    def test_pt_validator_oversized_returns_payload_too_large(self) -> None:
        from apps.common.errors import ErrorCode, ProblemDetailException
        from apps.common.validators.pt_file import (
            MAX_PT_SIZE_BYTES,
            validate_pt_structure,
        )

        with pytest.raises(ProblemDetailException) as excinfo:
            validate_pt_structure(b"\x00" * (MAX_PT_SIZE_BYTES + 1))
        assert excinfo.value.code is ErrorCode.PAYLOAD_TOO_LARGE


# ---------------------------------------------------------------------------
# B. JWT validation
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestJwtBoundaries:
    def test_token_signed_with_unrelated_key_is_rejected(self, owner) -> None:
        bad_jwt = pyjwt.encode(
            {
                "sub": str(owner.id),
                "iat": int(datetime.now(UTC).timestamp()),
                "exp": int(
                    (datetime.now(UTC) + timedelta(minutes=5)).timestamp()
                ),
                "token_type": "access",
                "jti": "x",
            },
            "another-key-32-bytes-totally-different!",
            algorithm="HS256",
        )
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {bad_jwt}")
        # Hit a protected endpoint; URLs are mounted in test settings.
        response = client.get("/voices/profiles")
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"

    def test_expired_token_rejected(self, owner) -> None:
        expired = pyjwt.encode(
            {
                "sub": str(owner.id),
                "iat": int(
                    (datetime.now(UTC) - timedelta(hours=2)).timestamp()
                ),
                "exp": int(
                    (datetime.now(UTC) - timedelta(hours=1)).timestamp()
                ),
                "token_type": "access",
                "jti": "y",
            },
            settings.JWT_SIGNING_KEY,
            algorithm="HS256",
        )
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {expired}")
        response = client.get("/voices/profiles")
        assert response.status_code == 401


# ---------------------------------------------------------------------------
# C. Ownership boundaries
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestOwnershipBoundaries:
    def test_stranger_cannot_read_other_users_profile(
        self, owner, stranger
    ) -> None:
        from unittest.mock import MagicMock, patch

        from apps.common.ids import generate_profile_id
        from apps.voices.models import VoiceProfile
        from apps.voices.services import VoiceProfileService

        profile_id = generate_profile_id()
        VoiceProfile.objects.create(
            id=profile_id,
            owner=owner,
            name="A",
            source=VoiceProfile.Source.UPLOADED,
            blob_path=f"profiles/{owner.id}/{profile_id}.pt",
            size_bytes=1024,
            sha256="0" * 64,
        )
        # The service factory builds real Azure clients which are not
        # configured under test settings; substitute a fake.
        fake_service = VoiceProfileService(storage=MagicMock(), queue=MagicMock())
        with patch(
            "apps.voices.views.get_voice_profile_service",
            return_value=fake_service,
        ):
            response = _client(stranger).get(f"/voices/profiles/{profile_id}")
        assert response.status_code == 403
        assert response.json()["code"] == "FORBIDDEN"

    def test_stranger_cannot_cancel_other_users_job(
        self, owner, stranger
    ) -> None:
        from apps.jobs.models import Job

        job = Job.objects.create(owner=owner, type=Job.Type.SYNTHESIZE)
        response = _client(stranger).post(f"/jobs/{job.id}/cancel")
        assert response.status_code == 403


# ---------------------------------------------------------------------------
# D. Rate limiting (only verifying the catalogue mapping; per-endpoint
#    quotas are exercised in test_throttling.py).
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestRateLimitProblemDetailMapping:
    def test_drf_throttled_maps_to_429_and_retry_after(self) -> None:
        from rest_framework.exceptions import Throttled

        from apps.common.errors import ErrorCode
        from apps.common.exceptions import problem_detail_exception_handler
        from apps.common.request_id import bind_request_id

        with bind_request_id("rid-rl"):
            response = problem_detail_exception_handler(
                Throttled(wait=42), context={}
            )
        assert response is not None
        assert response.status_code == 429
        assert response.data["code"] == ErrorCode.RATE_LIMITED.value
        assert response["Retry-After"] == "42"


# ---------------------------------------------------------------------------
# E. External-URL ingestion policy
# ---------------------------------------------------------------------------

class TestExternalUrlPolicy:
    """Requirement 8.4 declares external URL ingestion is forbidden by default.

    The Backend never accepts URL parameters in any audio / profile upload
    endpoint - inputs are always multipart/form-data file payloads. The
    serializers in :mod:`apps.voices.serializers` accept ``ref_audio`` /
    ``pt_file`` only as :class:`FileField`, so this test merely asserts that
    no serializer leaks a ``URLField`` in those positions.
    """

    def test_no_url_fields_in_upload_serializers(self) -> None:
        from rest_framework import serializers as drf_serializers

        from apps.voices.serializers import (
            CloneRequestSerializer,
            CreateFromAudioRequestSerializer,
            UploadPtRequestSerializer,
        )

        for serializer_cls in (
            CreateFromAudioRequestSerializer,
            UploadPtRequestSerializer,
            CloneRequestSerializer,
        ):
            instance = serializer_cls()
            for field in instance.fields.values():
                assert not isinstance(field, drf_serializers.URLField), (
                    f"{serializer_cls.__name__} unexpectedly accepts a URL "
                    f"field {field.field_name!r}"
                )


# ---------------------------------------------------------------------------
# F. TLS / WAF policy is enforced at the IaC layer; spot-check the bicep.
# ---------------------------------------------------------------------------

class TestEdgePolicies:
    def test_front_door_module_enforces_https_and_owasp(self) -> None:
        from pathlib import Path

        infra = Path(__file__).resolve().parents[4] / "infra" / "modules"
        text = (infra / "frontdoor.bicep").read_text(encoding="utf-8")
        assert "supportedProtocols: ['Https']" in text
        assert "Microsoft_DefaultRuleSet" in text
        assert "mode: 'Prevention'" in text
