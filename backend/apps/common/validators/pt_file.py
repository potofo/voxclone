"""Voice-profile ``.pt`` validation pipeline (Requirements 2.2, 2.3, 2.4, 2.5, 8.3).

The validator:

* enforces the 50 MiB upload cap;
* loads the pickle with ``torch.load(..., weights_only=True)`` so attacker-
  controlled custom classes cannot execute arbitrary code on the server;
* verifies the structure declared in design.md
  (``items`` list at the top level, each entry containing ``ref_code`` and
  ``ref_spk_embedding`` tensors);
* returns the SHA-256 digest of the input bytes for storage in the
  ``voice_profiles.sha256`` column.

Failures map onto :class:`ErrorCode.INVALID_PROFILE_FORMAT` or
:class:`ErrorCode.PAYLOAD_TOO_LARGE` so the DRF exception handler can surface
RFC 7807 responses.
"""
from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

import torch

from apps.common.errors import ErrorCode, ProblemDetailException

MAX_PT_SIZE_BYTES = 50 * 1024 * 1024  # 50 MiB

REQUIRED_TOP_LEVEL_KEYS: frozenset[str] = frozenset({"items"})
REQUIRED_ITEM_KEYS: frozenset[str] = frozenset({"ref_code", "ref_spk_embedding"})


@dataclass(frozen=True)
class PtValidationResult:
    size_bytes: int
    sha256: str


def validate_pt_structure(data: bytes) -> PtValidationResult:
    if not data:
        _reject("voice profile file is empty")
    size = len(data)
    if size > MAX_PT_SIZE_BYTES:
        raise ProblemDetailException(
            ErrorCode.PAYLOAD_TOO_LARGE,
            f"voice profile exceeds {MAX_PT_SIZE_BYTES} bytes",
            extra={"max_bytes": MAX_PT_SIZE_BYTES},
        )

    try:
        loaded = torch.load(io.BytesIO(data), weights_only=True)
    except Exception as exc:  # pickle errors, format errors, security blocks
        _reject(f"unable to load .pt file: {exc}")

    if not isinstance(loaded, dict):
        _reject("voice profile must be a dict at the top level")

    missing_top = REQUIRED_TOP_LEVEL_KEYS - loaded.keys()
    if missing_top:
        _reject(f"voice profile missing required keys: {sorted(missing_top)}")

    items = loaded["items"]
    if not isinstance(items, list) or not items:
        _reject("voice profile 'items' must be a non-empty list")

    for index, item in enumerate(items):
        if not isinstance(item, dict):
            _reject(f"voice profile item[{index}] is not a dict")
        missing_item = REQUIRED_ITEM_KEYS - item.keys()
        if missing_item:
            _reject(
                f"voice profile item[{index}] is missing keys: "
                f"{sorted(missing_item)}"
            )

    digest = hashlib.sha256(data).hexdigest()
    return PtValidationResult(size_bytes=size, sha256=digest)


def _reject(detail: str) -> None:
    raise ProblemDetailException(ErrorCode.INVALID_PROFILE_FORMAT, detail)


__all__ = [
    "MAX_PT_SIZE_BYTES",
    "REQUIRED_ITEM_KEYS",
    "REQUIRED_TOP_LEVEL_KEYS",
    "PtValidationResult",
    "validate_pt_structure",
]
