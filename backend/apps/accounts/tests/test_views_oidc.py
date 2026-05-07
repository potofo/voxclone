"""Integration tests for the OIDC login + callback views (Requirements 7.1, 7.2)."""
from __future__ import annotations

from typing import Any
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from django.conf import settings
from django.test import Client

from apps.accounts.models import User
from apps.accounts.oidc import OIDCStateStore


@pytest.fixture
def state_store() -> OIDCStateStore:
    return OIDCStateStore(ttl_seconds=600)


@pytest.fixture
def patched_state_store(state_store: OIDCStateStore):
    with patch("apps.accounts.views.get_default_state_store", return_value=state_store):
        yield state_store


@pytest.fixture
def stub_oidc_service():
    """Patch ``OIDCService`` constructor in views to a stub instance."""

    class _StubService:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.last_code: str | None = None
            self.last_nonce: str | None = None

        def build_authorization_url(self, *, state: str, nonce: str) -> str:
            return f"https://idp.example.com/authorize?state={state}&nonce={nonce}"

        def exchange_code(self, *, code: str):
            from apps.accounts.oidc import OIDCTokens

            self.last_code = code
            return OIDCTokens(
                id_token="id.tok",
                access_token="ms-access",
                refresh_token="ms-refresh",
                expires_in=3600,
            )

        def validate_id_token(self, _id_token: str, *, expected_nonce: str | None = None):
            self.last_nonce = expected_nonce
            return {
                "iss": settings.ENTRA_ISSUER,
                "aud": settings.ENTRA_CLIENT_ID,
                "oid": "user-oid-stub",
                "email": "stub@example.com",
                "name": "Stub User",
                "nonce": expected_nonce,
            }

        def upsert_user_from_claims(self, claims: dict[str, Any]) -> User:
            from apps.accounts.oidc import OIDCService

            return OIDCService.upsert_user_from_claims(self, claims)

    instance = _StubService()
    with patch("apps.accounts.views.OIDCService", return_value=instance):
        yield instance


@pytest.mark.django_db
class TestOIDCLoginView:
    def test_redirects_to_entra_authorization_url(
        self, client: Client, patched_state_store, stub_oidc_service
    ) -> None:
        response = client.get("/auth/oidc/login")
        assert response.status_code == 302
        location = response["Location"]
        parts = urlsplit(location)
        assert parts.netloc == "idp.example.com"
        params = parse_qs(parts.query)
        # State has been minted into the in-memory store.
        state = params["state"][0]
        assert state in patched_state_store._entries

    def test_includes_redirect_target_when_supplied(
        self, client: Client, patched_state_store, stub_oidc_service
    ) -> None:
        response = client.get("/auth/oidc/login?next=/dashboard")
        state_value = parse_qs(urlsplit(response["Location"]).query)["state"][0]
        payload = patched_state_store._entries[state_value]
        assert payload.redirect_target == "/dashboard"


@pytest.mark.django_db
class TestOIDCCallbackView:
    def test_creates_user_and_returns_access_token(
        self, client: Client, patched_state_store, stub_oidc_service
    ) -> None:
        payload = patched_state_store.create()
        response = client.get(
            f"/auth/oidc/callback?code=auth-code&state={payload.state}"
        )
        assert response.status_code == 200
        body = response.json()
        assert "access_token" in body
        assert body["expires_in"] == settings.ACCESS_TOKEN_TTL_MINUTES * 60
        # Refresh token issued via HttpOnly cookie.
        cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        assert cookie.value
        assert cookie["httponly"] is True
        # User was upserted.
        assert User.objects.filter(oid="user-oid-stub").exists()

    def test_unknown_state_returns_unauthorized(
        self, client: Client, patched_state_store, stub_oidc_service
    ) -> None:
        response = client.get("/auth/oidc/callback?code=x&state=never-issued")
        assert response.status_code == 401
        body = response.json()
        assert body["code"] == "UNAUTHORIZED"

    def test_missing_code_or_state_returns_unauthorized(
        self, client: Client, patched_state_store, stub_oidc_service
    ) -> None:
        response = client.get("/auth/oidc/callback")
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"

    def test_token_exchange_failure_returns_unauthorized(
        self, client: Client, patched_state_store
    ) -> None:
        from apps.accounts.oidc import OIDCAuthenticationError

        class _FailingService:
            def __init__(self, *_args, **_kwargs) -> None:
                pass

            def exchange_code(self, *, code):
                raise OIDCAuthenticationError("bad code")

            # Other methods unused for this case.
            def validate_id_token(self, *args, **kwargs):  # pragma: no cover
                raise AssertionError("should not be called")

            def upsert_user_from_claims(self, *args, **kwargs):  # pragma: no cover
                raise AssertionError("should not be called")

            def build_authorization_url(self, *args, **kwargs):  # pragma: no cover
                raise AssertionError("not used")

        with patch("apps.accounts.views.OIDCService", _FailingService):
            payload = patched_state_store.create()
            response = client.get(
                f"/auth/oidc/callback?code=bad&state={payload.state}"
            )
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"


@pytest.mark.django_db
class TestOIDCCallbackResponseHeaders:
    def test_response_includes_request_id_header(
        self, client: Client, patched_state_store, stub_oidc_service
    ) -> None:
        payload = patched_state_store.create()
        response = client.get(
            f"/auth/oidc/callback?code=c&state={payload.state}",
            headers={"x-request-id": "rid-callback"},
        )
        assert response.headers["X-Request-Id"] == "rid-callback"
