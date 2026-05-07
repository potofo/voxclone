"""Tests for JWT issuance helper (Requirements 7.3, 7.4)."""
from __future__ import annotations

import pytest
from django.conf import settings

from apps.accounts.models import User


@pytest.mark.django_db
class TestIssueTokenPair:
    @pytest.fixture
    def user(self) -> User:
        return User.objects.create_user(
            email="alice@example.com",
            oid="oid-alice",
            display_name="Alice",
            roles=["user"],
        )

    def test_returns_access_and_refresh_tokens(self, user: User) -> None:
        from apps.accounts.tokens import issue_token_pair

        pair = issue_token_pair(user)
        assert pair.access_token
        assert pair.refresh_token
        assert pair.access_expires_in == settings.ACCESS_TOKEN_TTL_MINUTES * 60

    def test_access_token_has_required_claims(self, user: User) -> None:
        import jwt

        from apps.accounts.tokens import issue_token_pair

        pair = issue_token_pair(user)
        decoded = jwt.decode(
            pair.access_token,
            settings.JWT_SIGNING_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        assert decoded["sub"] == str(user.id)
        assert decoded["oid"] == "oid-alice"
        assert decoded["email"] == "alice@example.com"
        assert decoded["roles"] == ["user"]
        assert "iat" in decoded
        assert "exp" in decoded
        assert "jti" in decoded
        assert decoded["token_type"] == "access"

    def test_admin_role_propagates_into_token(self) -> None:
        import jwt

        from apps.accounts.tokens import issue_token_pair

        admin = User.objects.create_user(
            email="admin@x.com",
            oid="oid-admin",
            roles=["admin", "user"],
        )
        pair = issue_token_pair(admin)
        decoded = jwt.decode(
            pair.access_token,
            settings.JWT_SIGNING_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        assert "admin" in decoded["roles"]

    def test_refresh_tokens_for_two_users_have_distinct_jti(
        self, user: User
    ) -> None:
        import jwt

        from apps.accounts.tokens import issue_token_pair

        other = User.objects.create_user(email="b@x.com", oid="oid-b")
        first = issue_token_pair(user)
        second = issue_token_pair(other)
        d1 = jwt.decode(
            first.refresh_token, settings.JWT_SIGNING_KEY, algorithms=[settings.JWT_ALGORITHM]
        )
        d2 = jwt.decode(
            second.refresh_token,
            settings.JWT_SIGNING_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        assert d1["jti"] != d2["jti"]


@pytest.mark.django_db
class TestRefreshCookieHelper:
    @pytest.fixture
    def user(self) -> User:
        return User.objects.create_user(email="a@x.com", oid="oid-a")

    def test_set_refresh_cookie_uses_secure_httponly_strict_path(
        self, user: User, rf
    ) -> None:
        from django.http import HttpResponse

        from apps.accounts.tokens import (
            issue_token_pair,
            set_refresh_cookie,
        )

        pair = issue_token_pair(user)
        response = HttpResponse(status=204)
        set_refresh_cookie(response, pair.refresh_token, secure=True)
        cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        assert cookie.value == pair.refresh_token
        assert cookie["httponly"] is True
        assert cookie["secure"] is True
        assert cookie["samesite"] == "Lax"
        assert cookie["path"] == settings.REFRESH_COOKIE_PATH

    def test_clear_refresh_cookie_expires_immediately(self) -> None:
        from django.http import HttpResponse

        from apps.accounts.tokens import clear_refresh_cookie

        response = HttpResponse(status=204)
        clear_refresh_cookie(response)
        cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        assert cookie.value == ""
        # max-age=0 indicates an expired cookie.
        assert cookie["max-age"] == 0


@pytest.fixture
def rf():
    from django.test import RequestFactory

    return RequestFactory()
