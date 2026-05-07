"""Tests for rate-limit throttle classes (Requirements 7.7, 7.8)."""
from __future__ import annotations

import pytest
from django.urls import path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.tokens import issue_token_pair
from apps.common.throttling import SynthesisRateThrottle, UserScopedRateThrottle


class _DefaultProtectedView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [UserScopedRateThrottle]

    def get(self, request):
        return Response({"ok": True})


class _SynthesisProtectedView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [SynthesisRateThrottle]

    def get(self, request):
        return Response({"ok": True})


_extra_urlpatterns = [
    path("test/throttle/default", _DefaultProtectedView.as_view()),
    path("test/throttle/synthesis", _SynthesisProtectedView.as_view()),
]


@pytest.fixture
def urlconf(monkeypatch):
    from django.urls import clear_url_caches, include
    from django.urls import path as urlpath

    from config import urls as root_urls

    monkeypatch.setattr(
        root_urls,
        "urlpatterns",
        [
            *root_urls.urlpatterns,
            urlpath("", include((_extra_urlpatterns, "throttle-tests"))),
        ],
    )
    clear_url_caches()
    yield
    clear_url_caches()


@pytest.fixture
def authed(db: None) -> tuple[APIClient, str]:
    user = User.objects.create_user(email="t@x.com", oid="oid-throttle")
    pair = issue_token_pair(user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {pair.access_token}")
    return client, pair.access_token


@pytest.fixture
def reset_throttle_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db
class TestUserScopedRateThrottle:
    def test_first_60_requests_succeed(
        self, authed, urlconf, reset_throttle_cache
    ) -> None:
        client, _token = authed
        for _ in range(60):
            response = client.get("/test/throttle/default")
            assert response.status_code == 200

    def test_61st_request_returns_429_with_retry_after(
        self, authed, urlconf, reset_throttle_cache
    ) -> None:
        client, _token = authed
        for _ in range(60):
            client.get("/test/throttle/default")
        blocked = client.get("/test/throttle/default")
        assert blocked.status_code == 429
        assert blocked.json()["code"] == "RATE_LIMITED"
        # Retry-After header is present and parseable as a positive integer.
        assert int(blocked.headers["Retry-After"]) >= 0


@pytest.mark.django_db
class TestSynthesisRateThrottle:
    def test_first_10_requests_succeed(
        self, authed, urlconf, reset_throttle_cache
    ) -> None:
        client, _token = authed
        for _ in range(10):
            assert client.get("/test/throttle/synthesis").status_code == 200

    def test_11th_request_returns_429(
        self, authed, urlconf, reset_throttle_cache
    ) -> None:
        client, _token = authed
        for _ in range(10):
            client.get("/test/throttle/synthesis")
        blocked = client.get("/test/throttle/synthesis")
        assert blocked.status_code == 429
        assert blocked.json()["code"] == "RATE_LIMITED"


@pytest.mark.django_db
class TestThrottlesAreUserScoped:
    def test_separate_users_have_independent_quota(
        self, urlconf, reset_throttle_cache
    ) -> None:
        u1 = User.objects.create_user(email="u1@x.com", oid="u1")
        u2 = User.objects.create_user(email="u2@x.com", oid="u2")
        c1 = APIClient()
        c1.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_token_pair(u1).access_token}")
        c2 = APIClient()
        c2.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_token_pair(u2).access_token}")

        # Exhaust user 1's synthesis quota.
        for _ in range(10):
            c1.get("/test/throttle/synthesis")
        assert c1.get("/test/throttle/synthesis").status_code == 429
        # User 2 must remain unaffected.
        assert c2.get("/test/throttle/synthesis").status_code == 200
