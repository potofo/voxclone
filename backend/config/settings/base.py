"""Common Django settings shared across environments."""
from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "insecure-development-secret-key")
DEBUG = False
ALLOWED_HOSTS: list[str] = os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "apps.common",
    "apps.accounts",
    "apps.voices",
    "apps.jobs",
]

MIDDLEWARE = [
    "apps.common.request_id.RequestIDMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

AUTH_USER_MODEL = "accounts.User"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "ja"
TIME_ZONE = "Asia/Tokyo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"

# Service-wide constants surfaced from environment when present, else defaults.
PROBLEM_DETAILS_TYPE_BASE_URL = os.environ.get(
    "PROBLEM_DETAILS_TYPE_BASE_URL",
    "https://api.qwen3-tts.example.com/errors",
)

CORS_ALLOWED_ORIGINS: list[str] = [
    o for o in os.environ.get("DJANGO_CORS_ALLOWED_ORIGINS", "").split(",") if o
]

# ------ Microsoft Entra ID (OIDC) ------------------------------------------
ENTRA_TENANT_ID = os.environ.get("ENTRA_TENANT_ID", "common")
ENTRA_CLIENT_ID = os.environ.get("ENTRA_CLIENT_ID", "")
ENTRA_CLIENT_SECRET = os.environ.get("ENTRA_CLIENT_SECRET", "")
ENTRA_REDIRECT_URI = os.environ.get(
    "ENTRA_REDIRECT_URI", "http://localhost:8000/auth/oidc/callback"
)
ENTRA_AUTHORIZATION_ENDPOINT = (
    f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}/oauth2/v2.0/authorize"
)
ENTRA_TOKEN_ENDPOINT = (
    f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}/oauth2/v2.0/token"
)
ENTRA_JWKS_URI = (
    f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}/discovery/v2.0/keys"
)
ENTRA_ISSUER = (
    f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}/v2.0"
)
OIDC_SCOPES = ("openid", "profile", "email", "offline_access")
OIDC_STATE_TTL_SECONDS = 600

# ------ JWT (djangorestframework-simplejwt) --------------------------------
JWT_SIGNING_KEY = os.environ.get("JWT_SIGNING_KEY", "insecure-test-jwt-signing-key")
JWT_ALGORITHM = os.environ.get("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_TTL_MINUTES = int(os.environ.get("JWT_ACCESS_TTL_MINUTES", "60"))
REFRESH_TOKEN_TTL_DAYS = int(os.environ.get("JWT_REFRESH_TTL_DAYS", "14"))
REFRESH_COOKIE_NAME = "qwen3_refresh"
REFRESH_COOKIE_PATH = "/auth"
REFRESH_COOKIE_DOMAIN = os.environ.get("REFRESH_COOKIE_DOMAIN")  # None -> host-only

# Audit logging for admin actions (Requirements 7.9).
AUDIT_LOGGER_NAME = "audit"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "EXCEPTION_HANDLER": "apps.common.exceptions.problem_detail_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [
        "apps.common.throttling.UserScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "default": "60/min",
        "synthesis": "10/min",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=ACCESS_TOKEN_TTL_MINUTES),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=REFRESH_TOKEN_TTL_DAYS),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "ALGORITHM": JWT_ALGORITHM,
    "SIGNING_KEY": JWT_SIGNING_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "sub",
    "TOKEN_TYPE_CLAIM": "token_type",
    "JTI_CLAIM": "jti",
}
