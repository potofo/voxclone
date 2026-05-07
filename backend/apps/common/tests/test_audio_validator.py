"""Tests for the audio-file validation pipeline (Requirements 1.4, 1.5, 4.6, 8.2)."""
from __future__ import annotations

import pytest

from apps.common.errors import ErrorCode, ProblemDetailException
from apps.common.validators.audio import (
    MAX_AUDIO_SIZE_BYTES,
    validate_audio_file,
)


def _wav_payload(extra_bytes: int = 1024) -> bytes:
    """Minimal but accepted WAV header followed by ``extra_bytes`` of zeros."""
    payload = b"RIFF" + (extra_bytes + 36).to_bytes(4, "little") + b"WAVE"
    return payload + b"\x00" * extra_bytes


def _mp3_payload(extra_bytes: int = 1024) -> bytes:
    return b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * extra_bytes


def _flac_payload(extra_bytes: int = 1024) -> bytes:
    return b"fLaC" + b"\x00" * extra_bytes


def _ogg_payload(extra_bytes: int = 1024) -> bytes:
    return b"OggS" + b"\x00" * extra_bytes


def _m4a_payload(extra_bytes: int = 1024) -> bytes:
    # ISO-BMFF: 4 bytes box size, "ftyp", then major brand "M4A "
    return (
        b"\x00\x00\x00\x20"
        + b"ftypM4A \x00\x00\x00\x00isommp42M4A \x00\x00\x00\x00"
        + b"\x00" * extra_bytes
    )


class TestValidAudioFiles:
    @pytest.mark.parametrize(
        ("filename", "data", "content_type"),
        [
            ("voice.wav", _wav_payload(), "audio/wav"),
            ("voice.mp3", _mp3_payload(), "audio/mpeg"),
            ("voice.flac", _flac_payload(), "audio/flac"),
            ("voice.ogg", _ogg_payload(), "audio/ogg"),
            ("voice.m4a", _m4a_payload(), "audio/mp4"),
        ],
    )
    def test_each_supported_format_passes(
        self, filename: str, data: bytes, content_type: str
    ) -> None:
        result = validate_audio_file(data, filename=filename, content_type=content_type)
        assert result.extension in {".wav", ".mp3", ".flac", ".ogg", ".m4a"}
        assert result.size_bytes == len(data)
        assert result.mime_type == content_type


class TestRejectedAudioFiles:
    def test_rejects_unsupported_extension(self) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_audio_file(b"\x00" * 100, filename="malicious.exe")
        assert excinfo.value.code is ErrorCode.INVALID_AUDIO_FORMAT

    def test_rejects_missing_extension(self) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_audio_file(b"\x00" * 100, filename="audio")
        assert excinfo.value.code is ErrorCode.INVALID_AUDIO_FORMAT

    def test_rejects_when_magic_bytes_disagree_with_extension(self) -> None:
        # Looks like a WAV by name but starts with PK\x03\x04 (zip).
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_audio_file(
                b"PK\x03\x04" + b"\x00" * 100, filename="x.wav"
            )
        assert excinfo.value.code is ErrorCode.INVALID_AUDIO_FORMAT

    def test_wav_must_contain_wave_marker(self) -> None:
        # RIFF without WAVE should be rejected.
        with pytest.raises(ProblemDetailException):
            validate_audio_file(
                b"RIFF\x24\x00\x00\x00AVI " + b"\x00" * 100, filename="x.wav"
            )

    def test_rejects_mime_mismatch(self) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_audio_file(
                _wav_payload(), filename="x.wav", content_type="application/zip"
            )
        assert excinfo.value.code is ErrorCode.INVALID_AUDIO_FORMAT

    def test_oversized_payload_returns_payload_too_large(self) -> None:
        oversized = _wav_payload(extra_bytes=MAX_AUDIO_SIZE_BYTES + 1)
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_audio_file(oversized, filename="big.wav")
        assert excinfo.value.code is ErrorCode.PAYLOAD_TOO_LARGE
        # max_bytes is exposed for clients to display friendly limits.
        assert excinfo.value.extra == {"max_bytes": MAX_AUDIO_SIZE_BYTES}

    def test_empty_payload_rejected(self) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_audio_file(b"", filename="x.wav")
        assert excinfo.value.code is ErrorCode.INVALID_AUDIO_FORMAT


class TestContentTypeOptional:
    def test_validation_succeeds_when_content_type_unknown(self) -> None:
        # Some browsers omit Content-Type for direct uploads; magic-bytes check
        # alone must still pass when the extension and signature agree.
        result = validate_audio_file(_flac_payload(), filename="x.flac")
        assert result.extension == ".flac"
        assert result.mime_type is None
