"""Tests that JWTAuthentication protects DRF endpoints (Requirements 7.5, 7.6)."""
from __future__ import annotations

import pytest
from django.urls import path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.tokens import issue_token_pair


class _ProtectedView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            {"oid": getattr(request.user, "oid", None), "email": request.user.email}
        )


_extra_urlpatterns = [path("test/protected", _ProtectedView.as_view())]


@pytest.fixture
def urlconf(settings, monkeypatch):
    """Mount the temporary protected route at /test/protected."""
    from django.urls import clear_url_caches, include
    from django.urls import path as urlpath

    from config import urls as root_urls

    monkeypatch.setattr(
        root_urls,
        "urlpatterns",
        [
            *root_urls.urlpatterns,
            urlpath("", include((_extra_urlpatterns, "tests"))),
        ],
    )
    settings.ROOT_URLCONF = "config.urls"
    clear_url_caches()
    yield
    clear_url_caches()


@pytest.fixture
def user(db: None) -> User:
    return User.objects.create_user(
        email="alice@example.com", oid="oid-alice", roles=["user"]
    )


@pytest.mark.django_db
class TestJWTAuthentication:
    def test_valid_access_token_grants_access(self, user: User, urlconf) -> None:
        client = APIClient()
        pair = issue_token_pair(user)
        response = client.get(
            "/test/protected", HTTP_AUTHORIZATION=f"Bearer {pair.access_token}"
        )
        assert response.status_code == 200
        assert response.json() == {"oid": "oid-alice", "email": "alice@example.com"}

    def test_missing_authorization_returns_401_problem_details(
        self, user: User, urlconf
    ) -> None:
        client = APIClient()
        response = client.get("/test/protected")
        assert response.status_code == 401
        assert response.headers["Content-Type"].startswith("application/problem+json")
        assert response.json()["code"] == "UNAUTHORIZED"

    def test_malformed_bearer_returns_401(self, user: User, urlconf) -> None:
        client = APIClient()
        response = client.get(
            "/test/protected", HTTP_AUTHORIZATION="Bearer not-a-jwt"
        )
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"

    def test_unknown_signing_key_rejected(
        self, user: User, urlconf, settings
    ) -> None:
        # Sign a token using an unrelated key; it must not validate.
        import jwt as pyjwt
        from django.utils import timezone

        bad = pyjwt.encode(
            {
                "sub": str(user.id),
                "iat": int(timezone.now().timestamp()),
                "exp": int(timezone.now().timestamp()) + 60,
                "token_type": "access",
                "jti": "x",
            },
            "totally-different-key-32-bytes!!!",
            algorithm="HS256",
        )
        client = APIClient()
        response = client.get("/test/protected", HTTP_AUTHORIZATION=f"Bearer {bad}")
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"
