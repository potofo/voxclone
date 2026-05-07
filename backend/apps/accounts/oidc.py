"""Microsoft Entra ID (OIDC) integration (Requirements 7.1, 7.2).

Provides:

* :class:`OIDCConfig` — endpoint and credential bundle, normally hydrated
  from Django settings.
* :class:`OIDCService` — pure helper that builds the authorization URL,
  exchanges authorization codes for tokens, validates ``id_token`` claims,
  and upserts our :class:`User` table from the resulting claims.
* :class:`OIDCStateStore` — in-process state/nonce ledger used by the login
  view to defend against CSRF and replay during the authorization round-trip.

The HTTP and ``id_token`` decode dependencies are injected so unit tests
never reach the network and never need real signing keys.
"""
from __future__ import annotations

import os
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx

from apps.accounts.models import User


class OIDCError(Exception):
    """Base class for OIDC errors raised by this module."""


class OIDCAuthenticationError(OIDCError):
    """The IdP rejected our token exchange or the id_token failed validation."""


class OIDCStateMismatchError(OIDCError):
    """State / nonce ledger lookup failed (replayed, expired, or unknown)."""


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OIDCConfig:
    tenant_id: str
    client_id: str
    client_secret: str
    redirect_uri: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    issuer: str
    scopes: tuple[str, ...] = ("openid", "profile", "email", "offline_access")

    @classmethod
    def from_settings(cls, settings: Any) -> OIDCConfig:
        return cls(
            tenant_id=settings.ENTRA_TENANT_ID,
            client_id=settings.ENTRA_CLIENT_ID,
            client_secret=settings.ENTRA_CLIENT_SECRET,
            redirect_uri=settings.ENTRA_REDIRECT_URI,
            authorization_endpoint=settings.ENTRA_AUTHORIZATION_ENDPOINT,
            token_endpoint=settings.ENTRA_TOKEN_ENDPOINT,
            jwks_uri=settings.ENTRA_JWKS_URI,
            issuer=settings.ENTRA_ISSUER,
            scopes=tuple(getattr(settings, "OIDC_SCOPES", cls.scopes)),
        )


# ---------------------------------------------------------------------------
# Token bundle returned by ``exchange_code``
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OIDCTokens:
    id_token: str
    access_token: str
    refresh_token: str | None
    expires_in: int


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

IdTokenDecoder = Callable[..., dict[str, Any]]
HttpClient = Any  # structural - any object with ``.post(url, *, data, timeout) -> Response``


def _default_id_token_decoder(
    id_token: str,
    *,
    nonce: str | None = None,
) -> dict[str, Any]:  # pragma: no cover - real impl wired up at runtime
    """Production decoder: verifies signature against JWKS.

    Replaced in tests with a stub that returns canned claims; the real
    implementation lives outside the unit-test surface so we do not require
    network/JWKS access.
    """
    raise NotImplementedError(
        "Production id_token decoder must be configured in OIDCService(...)"
    )


class OIDCService:
    def __init__(
        self,
        config: OIDCConfig,
        *,
        http_client: HttpClient | None = None,
        id_token_decoder: IdTokenDecoder | None = None,
    ) -> None:
        self.config = config
        self._http = http_client or httpx.Client(timeout=10.0)
        self._decode_id_token = id_token_decoder or _default_id_token_decoder

    # ------------------------------------------------------------------
    # Authorization URL
    # ------------------------------------------------------------------
    def build_authorization_url(self, *, state: str, nonce: str) -> str:
        params = {
            "client_id": self.config.client_id,
            "response_type": "code",
            "redirect_uri": self.config.redirect_uri,
            "response_mode": "query",
            "scope": " ".join(self.config.scopes),
            "state": state,
            "nonce": nonce,
        }
        return f"{self.config.authorization_endpoint}?{urlencode(params)}"

    # ------------------------------------------------------------------
    # Token exchange
    # ------------------------------------------------------------------
    def exchange_code(self, *, code: str) -> OIDCTokens:
        response = self._http.post(
            self.config.token_endpoint,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.config.redirect_uri,
                "client_id": self.config.client_id,
                "client_secret": self.config.client_secret,
            },
            timeout=10.0,
        )
        if response.status_code != 200:
            payload = _safe_json(response)
            error = payload.get("error", f"http_{response.status_code}")
            description = payload.get("error_description", "")
            raise OIDCAuthenticationError(f"{error}: {description}")
        body = response.json()
        return OIDCTokens(
            id_token=body["id_token"],
            access_token=body["access_token"],
            refresh_token=body.get("refresh_token"),
            expires_in=int(body.get("expires_in", 3600)),
        )

    # ------------------------------------------------------------------
    # ID-token validation
    # ------------------------------------------------------------------
    def validate_id_token(
        self,
        id_token: str,
        *,
        expected_nonce: str | None = None,
    ) -> dict[str, Any]:
        claims = self._decode_id_token(id_token, nonce=expected_nonce)
        if claims.get("iss") != self.config.issuer:
            raise OIDCAuthenticationError(f"iss mismatch: {claims.get('iss')!r}")
        aud = claims.get("aud")
        if aud != self.config.client_id and self.config.client_id not in (aud or []):
            raise OIDCAuthenticationError(f"aud mismatch: {aud!r}")
        return claims

    # ------------------------------------------------------------------
    # User upsert
    # ------------------------------------------------------------------
    def upsert_user_from_claims(self, claims: dict[str, Any]) -> User:
        oid = claims.get("oid") or claims.get("sub")
        if not oid:
            raise OIDCAuthenticationError("id_token is missing oid/sub")
        email = claims.get("email") or claims.get("preferred_username")
        if not email:
            raise OIDCAuthenticationError("id_token is missing email/preferred_username")
        display_name = claims.get("name", "")

        user, created = User.objects.get_or_create(
            oid=oid,
            defaults={"email": email, "display_name": display_name},
        )
        if not created:
            updates: dict[str, Any] = {}
            if user.email != email:
                updates["email"] = email
            if user.display_name != display_name:
                updates["display_name"] = display_name
            if updates:
                for k, v in updates.items():
                    setattr(user, k, v)
                user.save(update_fields=list(updates.keys()))
        return user


def _safe_json(response: Any) -> dict[str, Any]:
    try:
        return response.json()
    except Exception:  # pragma: no cover
        return {}


# ---------------------------------------------------------------------------
# State / nonce ledger
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OIDCStatePayload:
    state: str
    nonce: str
    redirect_target: str | None
    expires_at: float


@dataclass
class OIDCStateStore:
    """In-memory state ledger.

    Single-process by design - acceptable for the dev stack and PoC scale
    declared in requirements.md (internal users, no high concurrency). A
    Redis-backed implementation can replace it via dependency injection in
    higher environments.
    """

    ttl_seconds: int = 600
    _entries: dict[str, OIDCStatePayload] = field(default_factory=dict)

    def create(self, *, redirect_target: str | None = None) -> OIDCStatePayload:
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        payload = OIDCStatePayload(
            state=state,
            nonce=nonce,
            redirect_target=redirect_target,
            expires_at=time.monotonic() + max(self.ttl_seconds, 0),
        )
        self._entries[state] = payload
        return payload

    def consume(self, state: str) -> OIDCStatePayload:
        payload = self._entries.pop(state, None)
        if payload is None:
            raise OIDCStateMismatchError("unknown state")
        if payload.expires_at <= time.monotonic():
            raise OIDCStateMismatchError("state expired")
        return payload


# ---------------------------------------------------------------------------
# Module-level singletons
# ---------------------------------------------------------------------------

_state_store: OIDCStateStore | None = None


def get_default_state_store() -> OIDCStateStore:
    global _state_store
    if _state_store is None:
        ttl = int(os.environ.get("OIDC_STATE_TTL_SECONDS", "600"))
        _state_store = OIDCStateStore(ttl_seconds=ttl)
    return _state_store
