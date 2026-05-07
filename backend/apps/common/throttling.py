"""DRF throttle classes (Requirements 7.7, 7.8)."""
from __future__ import annotations

from rest_framework.throttling import UserRateThrottle


class UserScopedRateThrottle(UserRateThrottle):
    """Default per-user quota (60 req/min)."""

    scope = "default"


class SynthesisRateThrottle(UserRateThrottle):
    """Stricter per-user quota for synthesis-class endpoints (10 req/min)."""

    scope = "synthesis"
