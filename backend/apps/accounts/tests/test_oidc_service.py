"""Tests for the Entra ID OIDC service layer (Requirements 7.1, 7.2)."""
from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from apps.accounts.oidc import (
    OIDCAuthenticationError,
    OIDCConfig,
    OIDCService,
    OIDCStateMismatchError,
    OIDCStateStore,
)

# ---------- Fixtures ---------------------------------------------------------

@pytest.fixture
def config() -> OIDCConfig:
    return OIDCConfig(
        tenant_id="contoso",
        client_id="abc-client-id",
        client_secret="shh-secret",
        redirect_uri="https://app.example.com/auth/oidc/callback",
        authorization_endpoint="https://login.microsoftonline.com/contoso/oauth2/v2.0/authorize",
        token_endpoint="https://login.microsoftonline.com/contoso/oauth2/v2.0/token",
        jwks_uri="https://login.microsoftonline.com/contoso/discovery/v2.0/keys",
        issuer="https://login.microsoftonline.com/contoso/v2.0",
        scopes=("openid", "profile", "email", "offline_access"),
    )


class _StubResponse:
    def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict[str, Any]:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}: {self._payload}")


class _StubHttpClient:
    def __init__(self, response: _StubResponse) -> None:
        self.response = response
        self.last_url: str | None = None
        self.last_data: dict[str, Any] | None = None

    def post(
        self, url: str, *, data: dict[str, Any], timeout: float | None = None
    ) -> _StubResponse:
        self.last_url = url
        self.last_data = data
        return self.response


def _id_token_decoder_stub(claims: dict[str, Any]):
    def _decode(_id_token: str, *, nonce: str | None = None) -> dict[str, Any]:
        if nonce is not None and claims.get("nonce") != nonce:
            raise OIDCAuthenticationError("nonce mismatch")
        return claims

    return _decode


# ---------- OIDCConfig -------------------------------------------------------

class TestOIDCConfigFromSettings:
    def test_pulls_endpoints_from_django_settings(self, settings_override) -> None:
        config = OIDCConfig.from_settings(settings_override)
        assert config.client_id == "test-client"
        assert config.token_endpoint.endswith("/oauth2/v2.0/token")
        assert config.scopes == ("openid", "profile", "email", "offline_access")


@pytest.fixture
def settings_override(settings):
    settings.ENTRA_TENANT_ID = "contoso"
    settings.ENTRA_CLIENT_ID = "test-client"
    settings.ENTRA_CLIENT_SECRET = "test-secret"
    settings.ENTRA_REDIRECT_URI = "https://app.example.com/auth/oidc/callback"
    settings.ENTRA_AUTHORIZATION_ENDPOINT = (
        "https://login.microsoftonline.com/contoso/oauth2/v2.0/authorize"
    )
    settings.ENTRA_TOKEN_ENDPOINT = (
        "https://login.microsoftonline.com/contoso/oauth2/v2.0/token"
    )
    settings.ENTRA_JWKS_URI = (
        "https://login.microsoftonline.com/contoso/discovery/v2.0/keys"
    )
    settings.ENTRA_ISSUER = "https://login.microsoftonline.com/contoso/v2.0"
    return settings


# ---------- build_authorization_url ----------------------------------------

class TestBuildAuthorizationUrl:
    def test_includes_required_oidc_query_params(self, config: OIDCConfig) -> None:
        svc = OIDCService(config)
        url = svc.build_authorization_url(state="state-abc", nonce="nonce-xyz")
        parts = urlsplit(url)
        assert parts.scheme == "https"
        params = parse_qs(parts.query)
        assert params["client_id"] == ["abc-client-id"]
        assert params["redirect_uri"] == ["https://app.example.com/auth/oidc/callback"]
        assert params["response_type"] == ["code"]
        assert params["response_mode"] == ["query"]
        assert params["state"] == ["state-abc"]
        assert params["nonce"] == ["nonce-xyz"]
        assert " ".join(["openid", "profile", "email", "offline_access"]) in params["scope"][0]


# ---------- exchange_code ----------------------------------------------------

class TestExchangeCode:
    def test_posts_to_token_endpoint_with_authorization_code(
        self, config: OIDCConfig
    ) -> None:
        http = _StubHttpClient(
            _StubResponse(
                200,
                {
                    "id_token": "id.tok",
                    "access_token": "ms-access",
                    "refresh_token": "ms-refresh",
                    "expires_in": 3600,
                },
            )
        )
        svc = OIDCService(config, http_client=http)
        tokens = svc.exchange_code(code="auth-code-1")
        assert tokens.id_token == "id.tok"
        assert tokens.access_token == "ms-access"
        assert tokens.refresh_token == "ms-refresh"
        assert http.last_url == config.token_endpoint
        assert http.last_data == {
            "grant_type": "authorization_code",
            "code": "auth-code-1",
            "redirect_uri": config.redirect_uri,
            "client_id": config.client_id,
            "client_secret": config.client_secret,
        }

    def test_non_2xx_raises_authentication_error(self, config: OIDCConfig) -> None:
        http = _StubHttpClient(
            _StubResponse(400, {"error": "invalid_grant", "error_description": "bad code"})
        )
        svc = OIDCService(config, http_client=http)
        with pytest.raises(OIDCAuthenticationError) as excinfo:
            svc.exchange_code(code="bad-code")
        assert "invalid_grant" in str(excinfo.value)


# ---------- validate_id_token -----------------------------------------------

class TestValidateIdToken:
    def test_returns_decoded_claims_on_match(self, config: OIDCConfig) -> None:
        claims = {
            "iss": config.issuer,
            "aud": config.client_id,
            "oid": "user-oid-1",
            "email": "alice@contoso.com",
            "name": "Alice",
            "nonce": "nonce-xyz",
        }
        svc = OIDCService(
            config,
            id_token_decoder=_id_token_decoder_stub(claims),
        )
        out = svc.validate_id_token("id.token", expected_nonce="nonce-xyz")
        assert out == claims

    def test_raises_when_nonce_mismatched(self, config: OIDCConfig) -> None:
        claims = {
            "iss": config.issuer,
            "aud": config.client_id,
            "oid": "user-oid-1",
            "email": "a@b.com",
            "nonce": "expected",
        }
        svc = OIDCService(
            config,
            id_token_decoder=_id_token_decoder_stub(claims),
        )
        with pytest.raises(OIDCAuthenticationError):
            svc.validate_id_token("id.token", expected_nonce="other")

    def test_raises_when_iss_does_not_match(self, config: OIDCConfig) -> None:
        bad_claims = {
            "iss": "https://malicious.example.com",
            "aud": config.client_id,
            "oid": "user-oid-1",
            "email": "a@b.com",
            "nonce": "ok",
        }
        svc = OIDCService(
            config,
            id_token_decoder=_id_token_decoder_stub(bad_claims),
        )
        with pytest.raises(OIDCAuthenticationError, match="iss"):
            svc.validate_id_token("id.token", expected_nonce="ok")

    def test_raises_when_aud_does_not_match(self, config: OIDCConfig) -> None:
        bad_claims = {
            "iss": config.issuer,
            "aud": "other-client",
            "oid": "user-oid-1",
            "email": "a@b.com",
            "nonce": "ok",
        }
        svc = OIDCService(
            config,
            id_token_decoder=_id_token_decoder_stub(bad_claims),
        )
        with pytest.raises(OIDCAuthenticationError, match="aud"):
            svc.validate_id_token("id.token", expected_nonce="ok")


# ---------- upsert_user ------------------------------------------------------

@pytest.mark.django_db
class TestUpsertUserFromClaims:
    def test_creates_new_user_when_oid_unknown(self, config: OIDCConfig) -> None:
        svc = OIDCService(config)
        user = svc.upsert_user_from_claims(
            {"oid": "new-oid", "email": "new@x.com", "name": "New User"}
        )
        assert user.email == "new@x.com"
        assert user.oid == "new-oid"
        assert user.display_name == "New User"

    def test_updates_existing_user_email_and_name(self, config: OIDCConfig) -> None:
        from apps.accounts.models import User

        User.objects.create_user(
            email="old@x.com", oid="known-oid", display_name="Old"
        )
        svc = OIDCService(config)
        user = svc.upsert_user_from_claims(
            {"oid": "known-oid", "email": "new@x.com", "name": "New"}
        )
        assert user.email == "new@x.com"
        assert user.display_name == "New"
        assert User.objects.count() == 1

    def test_falls_back_to_preferred_username_when_email_missing(
        self, config: OIDCConfig
    ) -> None:
        svc = OIDCService(config)
        user = svc.upsert_user_from_claims(
            {"oid": "x", "preferred_username": "x@example.com", "name": "X"}
        )
        assert user.email == "x@example.com"


# ---------- OIDCStateStore ---------------------------------------------------

class TestOIDCStateStore:
    def test_round_trip_state_returns_stored_payload(self) -> None:
        store = OIDCStateStore(ttl_seconds=60)
        payload = store.create(redirect_target="/dashboard")
        retrieved = store.consume(payload.state)
        assert retrieved.nonce == payload.nonce
        assert retrieved.redirect_target == "/dashboard"

    def test_consume_can_only_succeed_once(self) -> None:
        store = OIDCStateStore(ttl_seconds=60)
        payload = store.create()
        store.consume(payload.state)
        with pytest.raises(OIDCStateMismatchError):
            store.consume(payload.state)

    def test_unknown_state_rejected(self) -> None:
        store = OIDCStateStore(ttl_seconds=60)
        with pytest.raises(OIDCStateMismatchError):
            store.consume("never-issued")

    def test_expired_state_rejected(self) -> None:
        store = OIDCStateStore(ttl_seconds=0)
        payload = store.create()
        # ttl_seconds=0 forces immediate expiry on the next clock tick.
        with pytest.raises(OIDCStateMismatchError):
            store.consume(payload.state)
