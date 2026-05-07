"""Development settings (local docker-compose stack)."""
from __future__ import annotations

import os

from .base import *  # noqa: F403

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "*"]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "qwen3"),
        "USER": os.environ.get("POSTGRES_USER", "qwen3"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "qwen3"),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "OPTIONS": {
            "sslmode": os.environ.get("DATABASE_SSL_MODE", "disable"),
        },
    }
}
