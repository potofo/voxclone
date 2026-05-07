"""Tests for the ``.pt`` voice-profile validator (Requirements 2.2, 2.3, 2.4, 2.5, 8.3)."""
from __future__ import annotations

import hashlib
import io

import pytest
import torch

from apps.common.errors import ErrorCode, ProblemDetailException
from apps.common.validators.pt_file import (
    MAX_PT_SIZE_BYTES,
    validate_pt_structure,
)


def _serialize(payload) -> bytes:
    buf = io.BytesIO()
    torch.save(payload, buf)
    return buf.getvalue()


def _valid_payload() -> dict:
    return {
        "items": [
            {
                "ref_code": torch.zeros(1, 4, dtype=torch.float32),
                "ref_spk_embedding": torch.zeros(192, dtype=torch.float32),
                "x_vector_only_mode": False,
                "icl_mode": True,
                "ref_text": "こんにちは",
            }
        ]
    }


class TestValidPtFile:
    def test_returns_size_and_sha256(self) -> None:
        data = _serialize(_valid_payload())
        result = validate_pt_structure(data)
        assert result.size_bytes == len(data)
        assert result.sha256 == hashlib.sha256(data).hexdigest()
        assert len(result.sha256) == 64

    def test_accepts_multiple_items_when_each_has_required_keys(self) -> None:
        payload = {
            "items": [
                {
                    "ref_code": torch.zeros(1, 4),
                    "ref_spk_embedding": torch.zeros(192),
                },
                {
                    "ref_code": torch.zeros(1, 4),
                    "ref_spk_embedding": torch.zeros(192),
                },
            ]
        }
        result = validate_pt_structure(_serialize(payload))
        assert result.size_bytes > 0


class TestRejectedPtFile:
    def test_empty_payload_rejected(self) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_pt_structure(b"")
        assert excinfo.value.code is ErrorCode.INVALID_PROFILE_FORMAT

    def test_corrupt_bytes_rejected(self) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_pt_structure(b"\x00\x01\x02not-a-pickle")
        assert excinfo.value.code is ErrorCode.INVALID_PROFILE_FORMAT

    def test_oversized_returns_payload_too_large(self) -> None:
        big = b"\x80\x02" + b"\x00" * MAX_PT_SIZE_BYTES
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_pt_structure(big)
        assert excinfo.value.code is ErrorCode.PAYLOAD_TOO_LARGE
        assert excinfo.value.extra == {"max_bytes": MAX_PT_SIZE_BYTES}

    def test_top_level_must_be_dict(self) -> None:
        data = _serialize([{"items": []}])  # list at top level
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_pt_structure(data)
        assert excinfo.value.code is ErrorCode.INVALID_PROFILE_FORMAT

    def test_missing_items_key_rejected(self) -> None:
        payload = {
            "wrong_key": [
                {
                    "ref_code": torch.zeros(1),
                    "ref_spk_embedding": torch.zeros(1),
                }
            ]
        }
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_pt_structure(_serialize(payload))
        assert excinfo.value.code is ErrorCode.INVALID_PROFILE_FORMAT
        assert "items" in excinfo.value.detail

    def test_empty_items_list_rejected(self) -> None:
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_pt_structure(_serialize({"items": []}))
        assert excinfo.value.code is ErrorCode.INVALID_PROFILE_FORMAT

    def test_item_missing_ref_code_rejected(self) -> None:
        payload = {
            "items": [
                {
                    "ref_spk_embedding": torch.zeros(192),
                    # ref_code missing
                }
            ]
        }
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_pt_structure(_serialize(payload))
        assert excinfo.value.code is ErrorCode.INVALID_PROFILE_FORMAT
        assert "ref_code" in excinfo.value.detail

    def test_item_missing_ref_spk_embedding_rejected(self) -> None:
        payload = {
            "items": [
                {
                    "ref_code": torch.zeros(1, 4),
                    # ref_spk_embedding missing
                }
            ]
        }
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_pt_structure(_serialize(payload))
        assert excinfo.value.code is ErrorCode.INVALID_PROFILE_FORMAT
        assert "ref_spk_embedding" in excinfo.value.detail


class TestSecureLoad:
    def test_uses_weights_only_true_so_arbitrary_pickles_are_blocked(self) -> None:
        # A pickle that would invoke os.system() if weights_only=False.
        import pickle

        class _Boom:
            def __reduce__(self):
                import os

                return (os.system, ("echo pwned",))

        malicious = pickle.dumps({"items": [_Boom()]})
        with pytest.raises(ProblemDetailException) as excinfo:
            validate_pt_structure(malicious)
        assert excinfo.value.code is ErrorCode.INVALID_PROFILE_FORMAT
