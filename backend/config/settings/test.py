"""Test settings - SQLite in-memory for fast unit tests.

Postgres-only features (e.g., django.contrib.postgres ArrayField) are not used
in models so SQLite parity is preserved. Integration tests that require
Postgres-specific behaviour should be marked ``@pytest.mark.integration`` and
override DATABASES via fixtures.
"""
from __future__ import annotations

from .base import *  # noqa: F403

DEBUG = False
ALLOWED_HOSTS = ["*"]
SECRET_KEY = "test-secret-key"

# Override settings whose defaults are too short for JWT signing (RFC 7518).
JWT_SIGNING_KEY = "test-jwt-signing-key-32-bytes-min!"
SIMPLE_JWT = {**SIMPLE_JWT, "SIGNING_KEY": JWT_SIGNING_KEY}  # noqa: F405

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Mirror the production REST_FRAMEWORK config but loosen permissions and keep
# the same throttle rates so quota tests can exercise real boundaries.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
    ],
}
