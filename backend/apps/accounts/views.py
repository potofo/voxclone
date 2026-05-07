"""HTTP views for the accounts app (Requirements 7.1, 7.2, 7.5)."""
from __future__ import annotations

from django.conf import settings
from django.http import HttpRequest, HttpResponseRedirect, JsonResponse

from apps.accounts.oidc import (
    OIDCAuthenticationError,
    OIDCConfig,
    OIDCService,
    OIDCStateMismatchError,
    get_default_state_store,
)
from apps.accounts.tokens import (
    issue_token_pair,
    rotate_refresh_token,
    set_refresh_cookie,
)
from apps.common.errors import ErrorCode, build_problem_details
from apps.common.exceptions import PROBLEM_CONTENT_TYPE
from apps.common.request_id import current_request_id


def _problem_response(code: ErrorCode, *, detail: str, status: int | None = None):
    payload = build_problem_details(
        code,
        detail=detail,
        request_id=current_request_id(),
        type_base_url=getattr(
            settings, "PROBLEM_DETAILS_TYPE_BASE_URL",
            "https://api.qwen3-tts.example.com/errors",
        ),
    )
    response = JsonResponse(payload, status=status or code.http_status)
    response["Content-Type"] = PROBLEM_CONTENT_TYPE
    return response


def oidc_login(request: HttpRequest):
    """Begin the Entra ID authorization code flow.

    Generates state + nonce, stores them, then redirects the browser to the
    IdP authorization endpoint (Requirements 7.1).
    """
    redirect_target = request.GET.get("next")
    store = get_default_state_store()
    payload = store.create(redirect_target=redirect_target)

    service = OIDCService(OIDCConfig.from_settings(settings))
    url = service.build_authorization_url(state=payload.state, nonce=payload.nonce)
    return HttpResponseRedirect(url)


def oidc_callback(request: HttpRequest):
    """Complete the Entra ID flow and mint our own JWT pair (Requirements 7.2)."""
    code = request.GET.get("code")
    state = request.GET.get("state")
    if not code or not state:
        return _problem_response(
            ErrorCode.UNAUTHORIZED,
            detail="missing code or state in callback",
        )

    store = get_default_state_store()
    try:
        state_payload = store.consume(state)
    except OIDCStateMismatchError as exc:
        return _problem_response(
            ErrorCode.UNAUTHORIZED,
            detail=f"invalid state: {exc}",
        )

    service = OIDCService(OIDCConfig.from_settings(settings))
    try:
        tokens = service.exchange_code(code=code)
        claims = service.validate_id_token(
            tokens.id_token, expected_nonce=state_payload.nonce
        )
        user = service.upsert_user_from_claims(claims)
    except OIDCAuthenticationError as exc:
        return _problem_response(ErrorCode.UNAUTHORIZED, detail=str(exc))

    pair = issue_token_pair(user)
    body = {
        "access_token": pair.access_token,
        "expires_in": pair.access_expires_in,
        "token_type": "Bearer",
    }
    if state_payload.redirect_target:
        body["redirect_target"] = state_payload.redirect_target
    response = JsonResponse(body, status=200)
    set_refresh_cookie(response, pair.refresh_token, secure=not settings.DEBUG)
    return response


def oidc_logout(request: HttpRequest):
    """Clear the refresh cookie (Access token discarded by the client)."""
    from apps.accounts.tokens import clear_refresh_cookie

    response = JsonResponse({"status": "logged_out"}, status=200)
    clear_refresh_cookie(response)
    return response


def refresh_token(request: HttpRequest):
    """Rotate the refresh token and issue a fresh access token (Requirements 7.4)."""
    if request.method != "POST":
        return _problem_response(
            ErrorCode.UNAUTHORIZED, detail="POST required"
        )
    raw_refresh = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
    if not raw_refresh:
        return _problem_response(
            ErrorCode.UNAUTHORIZED, detail="refresh cookie missing"
        )
    try:
        rotated = rotate_refresh_token(raw_refresh)
    except Exception as exc:
        return _problem_response(
            ErrorCode.UNAUTHORIZED, detail=f"refresh token rejected: {exc}"
        )

    response = JsonResponse(
        {
            "access_token": rotated.access_token,
            "expires_in": rotated.access_expires_in,
            "token_type": "Bearer",
        },
        status=200,
    )
    set_refresh_cookie(response, rotated.refresh_token, secure=not settings.DEBUG)
    return response


__all__ = ["oidc_callback", "oidc_login", "oidc_logout", "refresh_token"]
