"""Tests for the refresh-token rotation view (Requirements 7.4, 7.5, 7.6)."""
from __future__ import annotations

import pytest
from django.conf import settings
from django.test import Client

from apps.accounts.models import User
from apps.accounts.tokens import issue_token_pair


@pytest.fixture
def user(db: None) -> User:
    return User.objects.create_user(
        email="alice@example.com",
        oid="oid-alice",
        roles=["user"],
    )


@pytest.fixture
def issued(user: User):
    return issue_token_pair(user)


@pytest.mark.django_db
class TestRefreshView:
    def test_returns_new_access_token_and_rotates_refresh_cookie(
        self, client: Client, issued
    ) -> None:
        client.cookies[settings.REFRESH_COOKIE_NAME] = issued.refresh_token
        response = client.post("/auth/refresh")
        assert response.status_code == 200
        body = response.json()
        new_access = body["access_token"]
        assert new_access
        assert body["expires_in"] == settings.ACCESS_TOKEN_TTL_MINUTES * 60
        # A new refresh token has been written to the cookie.
        rotated_cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        assert rotated_cookie.value
        assert rotated_cookie.value != issued.refresh_token
        assert rotated_cookie["httponly"] is True

    def test_old_refresh_token_is_blacklisted_after_rotation(
        self, client: Client, issued
    ) -> None:
        client.cookies[settings.REFRESH_COOKIE_NAME] = issued.refresh_token
        first = client.post("/auth/refresh")
        assert first.status_code == 200
        # Replay the original (now-blacklisted) refresh.
        client.cookies[settings.REFRESH_COOKIE_NAME] = issued.refresh_token
        replay = client.post("/auth/refresh")
        assert replay.status_code == 401
        assert replay.json()["code"] == "UNAUTHORIZED"

    def test_missing_cookie_returns_unauthorized(self, client: Client) -> None:
        response = client.post("/auth/refresh")
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"

    def test_malformed_cookie_returns_unauthorized(self, client: Client) -> None:
        client.cookies[settings.REFRESH_COOKIE_NAME] = "not-a-real-jwt"
        response = client.post("/auth/refresh")
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"
