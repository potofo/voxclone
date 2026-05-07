"""JWT issuance and refresh-cookie helpers (Requirements 7.3, 7.4, 7.5).

Wraps ``rest_framework_simplejwt`` so the rest of the codebase issues tokens
through a single, opinionated helper rather than poking at simplejwt's
internals everywhere.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.http import HttpResponse
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: str
    access_expires_in: int


def issue_token_pair(user: User) -> TokenPair:
    """Mint an access + refresh token pair carrying our custom claim set."""
    refresh = RefreshToken.for_user(user)
    _embed_user_claims(refresh, user)

    access = refresh.access_token
    _embed_user_claims(access, user)

    return TokenPair(
        access_token=str(access),
        refresh_token=str(refresh),
        access_expires_in=settings.ACCESS_TOKEN_TTL_MINUTES * 60,
    )


def _embed_user_claims(token: Any, user: User) -> None:
    token["oid"] = user.oid
    token["email"] = user.email
    token["roles"] = list(user.roles or [])


def rotate_refresh_token(raw_refresh: str) -> TokenPair:
    """Validate ``raw_refresh``, blacklist it, and mint a new pair.

    Raises ``TokenError`` (or :class:`rest_framework_simplejwt.exceptions.InvalidToken`)
    when the refresh token is invalid, expired, malformed, or already
    blacklisted (Requirements 7.4 — refresh-token rotation).
    """
    try:
        refresh = RefreshToken(raw_refresh)
    except TokenError as exc:
        raise InvalidToken(str(exc)) from exc

    user_id = refresh.get(settings.SIMPLE_JWT["USER_ID_CLAIM"])
    user = User.objects.get(pk=user_id)

    # Blacklist the consumed refresh before minting a new pair.
    try:
        refresh.blacklist()
    except AttributeError:  # pragma: no cover - blacklist app missing
        pass

    return issue_token_pair(user)


# ---------------------------------------------------------------------------
# Refresh cookie helpers
# ---------------------------------------------------------------------------

_DEFAULT_SAMESITE = "Lax"


def set_refresh_cookie(
    response: HttpResponse,
    refresh_token: str,
    *,
    secure: bool = True,
    samesite: str = _DEFAULT_SAMESITE,
) -> None:
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.REFRESH_TOKEN_TTL_DAYS * 24 * 60 * 60,
        path=settings.REFRESH_COOKIE_PATH,
        domain=settings.REFRESH_COOKIE_DOMAIN,
        httponly=True,
        secure=secure,
        samesite=samesite,
    )


def clear_refresh_cookie(response: HttpResponse) -> None:
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value="",
        max_age=0,
        path=settings.REFRESH_COOKIE_PATH,
        domain=settings.REFRESH_COOKIE_DOMAIN,
        httponly=True,
        secure=True,
        samesite=_DEFAULT_SAMESITE,
    )
