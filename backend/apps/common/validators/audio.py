"""Audio-file validation pipeline (Requirements 1.4, 1.5, 4.6, 8.2).

The pipeline rejects uploads that fail any of the following checks:

1. **Extension**: must be one of ``.wav``, ``.mp3``, ``.flac``, ``.m4a``,
   ``.ogg``.
2. **Size**: payload must be non-empty and ≤ 20 MiB.
3. **Magic bytes**: the file's leading bytes must agree with its extension.
   This blocks renamed binaries (e.g. ``malicious.exe`` saved as ``x.wav``).
4. **MIME type** (when supplied): must be on the accept-list for that
   extension. Browsers that omit Content-Type are tolerated; the magic-bytes
   check still catches mismatches.

On failure the pipeline raises :class:`ProblemDetailException` carrying
:class:`ErrorCode.INVALID_AUDIO_FORMAT` or
:class:`ErrorCode.PAYLOAD_TOO_LARGE` so the DRF exception handler emits the
right RFC 7807 response.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePath

from apps.common.errors import ErrorCode, ProblemDetailException

MAX_AUDIO_SIZE_BYTES = 20 * 1024 * 1024  # 20 MiB

ALLOWED_AUDIO_FORMATS: dict[str, frozenset[str]] = {
    ".wav": frozenset({"audio/wav", "audio/x-wav", "audio/wave"}),
    ".mp3": frozenset({"audio/mpeg", "audio/mp3"}),
    ".flac": frozenset({"audio/flac", "audio/x-flac"}),
    ".m4a": frozenset({"audio/mp4", "audio/x-m4a", "audio/aac"}),
    ".ogg": frozenset({"audio/ogg", "audio/x-ogg", "audio/vorbis"}),
}


@dataclass(frozen=True)
class AudioValidationResult:
    extension: str
    mime_type: str | None
    size_bytes: int


def validate_audio_file(
    data: bytes,
    *,
    filename: str,
    content_type: str | None = None,
) -> AudioValidationResult:
    extension = _extension_of(filename)
    if extension not in ALLOWED_AUDIO_FORMATS:
        raise ProblemDetailException(
            ErrorCode.INVALID_AUDIO_FORMAT,
            f"unsupported audio extension: {extension or '(missing)'}",
        )
    size = len(data)
    if size == 0:
        raise ProblemDetailException(
            ErrorCode.INVALID_AUDIO_FORMAT,
            "audio file is empty",
        )
    if size > MAX_AUDIO_SIZE_BYTES:
        raise ProblemDetailException(
            ErrorCode.PAYLOAD_TOO_LARGE,
            f"audio file exceeds {MAX_AUDIO_SIZE_BYTES} bytes",
            extra={"max_bytes": MAX_AUDIO_SIZE_BYTES},
        )
    if content_type is not None and content_type not in ALLOWED_AUDIO_FORMATS[extension]:
        raise ProblemDetailException(
            ErrorCode.INVALID_AUDIO_FORMAT,
            f"content-type {content_type!r} does not match extension {extension}",
        )
    if not _magic_bytes_match(extension, data):
        raise ProblemDetailException(
            ErrorCode.INVALID_AUDIO_FORMAT,
            f"file signature does not match extension {extension}",
        )
    return AudioValidationResult(
        extension=extension,
        mime_type=content_type,
        size_bytes=size,
    )


def _extension_of(filename: str) -> str:
    return PurePath(filename).suffix.lower()


def _magic_bytes_match(extension: str, data: bytes) -> bool:
    head = data[:32]
    if extension == ".wav":
        return head.startswith(b"RIFF") and head[8:12] == b"WAVE"
    if extension == ".mp3":
        # ID3 tag, or one of the MPEG audio frame sync words.
        return head.startswith(b"ID3") or _starts_with_any(
            head,
            (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xfa"),
        )
    if extension == ".flac":
        return head.startswith(b"fLaC")
    if extension == ".ogg":
        return head.startswith(b"OggS")
    if extension == ".m4a":
        # ISO-BMFF: 4 bytes box size, then "ftyp", then a major brand
        # belonging to the M4A family.
        if head[4:8] != b"ftyp":
            return False
        major_brand = head[8:12]
        return major_brand in {b"M4A ", b"mp42", b"isom", b"M4B ", b"M4P "}
    return False  # pragma: no cover - guarded by extension check above


def _starts_with_any(data: bytes, candidates: Iterable[bytes]) -> bool:
    return any(data.startswith(prefix) for prefix in candidates)


__all__ = [
    "ALLOWED_AUDIO_FORMATS",
    "MAX_AUDIO_SIZE_BYTES",
    "AudioValidationResult",
    "validate_audio_file",
]
