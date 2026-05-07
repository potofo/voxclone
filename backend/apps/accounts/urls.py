from __future__ import annotations

from django.urls import path

from apps.accounts.views import (
    oidc_callback,
    oidc_login,
    oidc_logout,
    refresh_token,
)

app_name = "accounts"

urlpatterns = [
    path("oidc/login", oidc_login, name="oidc-login"),
    path("oidc/callback", oidc_callback, name="oidc-callback"),
    path("oidc/logout", oidc_logout, name="oidc-logout"),
    path("refresh", refresh_token, name="refresh"),
]
