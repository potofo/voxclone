"""Prefixed ULID generators for domain entity identifiers.

Profile IDs use the ``vp_`` prefix and job IDs use ``job_`` (Requirements 10.6).
The 26-character body is Crockford-Base32 ULID, lexicographically sortable by
generation time.
"""
from __future__ import annotations

import re

from ulid import ULID

PROFILE_ID_PREFIX = "vp"
JOB_ID_PREFIX = "job"

_ULID_BODY = r"[0-9A-HJKMNP-TV-Z]{26}"
_PROFILE_ID_RE = re.compile(rf"^{PROFILE_ID_PREFIX}_{_ULID_BODY}$")
_JOB_ID_RE = re.compile(rf"^{JOB_ID_PREFIX}_{_ULID_BODY}$")


def generate_profile_id() -> str:
    """Return a freshly generated voice-profile identifier (``vp_<ULID>``)."""
    return f"{PROFILE_ID_PREFIX}_{ULID()}"


def generate_job_id() -> str:
    """Return a freshly generated job identifier (``job_<ULID>``)."""
    return f"{JOB_ID_PREFIX}_{ULID()}"


def is_profile_id(value: str) -> bool:
    return bool(_PROFILE_ID_RE.match(value))


def is_job_id(value: str) -> bool:
    return bool(_JOB_ID_RE.match(value))
