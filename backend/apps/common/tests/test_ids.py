"""Tests for prefixed-ULID generators (Requirements 10.6)."""
from __future__ import annotations

import re

import pytest

from apps.common.ids import (
    JOB_ID_PREFIX,
    PROFILE_ID_PREFIX,
    generate_job_id,
    generate_profile_id,
    is_job_id,
    is_profile_id,
)

ULID_BODY_PATTERN = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")


class TestGenerateProfileId:
    def test_starts_with_vp_prefix(self) -> None:
        assert generate_profile_id().startswith(f"{PROFILE_ID_PREFIX}_")

    def test_total_length_fits_design_column(self) -> None:
        # design.md: voice_profiles.id VARCHAR(32) -> ``vp_`` (3) + ULID (26) = 29
        assert len(generate_profile_id()) == 29

    def test_body_is_canonical_crockford_base32_ulid(self) -> None:
        body = generate_profile_id().split("_", 1)[1]
        assert ULID_BODY_PATTERN.match(body)

    def test_subsequent_ids_are_unique(self) -> None:
        ids = {generate_profile_id() for _ in range(100)}
        assert len(ids) == 100


class TestGenerateJobId:
    def test_starts_with_job_prefix(self) -> None:
        assert generate_job_id().startswith(f"{JOB_ID_PREFIX}_")

    def test_total_length_fits_design_column(self) -> None:
        # design.md: jobs.id VARCHAR(36) -> ``job_`` (4) + ULID (26) = 30
        assert len(generate_job_id()) == 30

    def test_body_is_canonical_crockford_base32_ulid(self) -> None:
        body = generate_job_id().split("_", 1)[1]
        assert ULID_BODY_PATTERN.match(body)

    def test_ids_generated_across_milliseconds_are_lexicographically_sortable(self) -> None:
        import time

        ids: list[str] = []
        for _ in range(5):
            ids.append(generate_job_id())
            time.sleep(0.002)
        assert ids == sorted(ids)


class TestIsProfileId:
    @pytest.mark.parametrize(
        "candidate",
        ["vp_01HZX2A4Q3RAB6CDV0MAYNB7K9", "vp_01J0000000000000000000ABCD"],
    )
    def test_valid_profile_id_recognised(self, candidate: str) -> None:
        assert is_profile_id(candidate)

    @pytest.mark.parametrize(
        "candidate",
        [
            "",
            "vp_short",
            "vp_01HZX2A4Q3RAB6CDV0MAYNB7K!",
            "job_01HZX2A4Q3RAB6CDV0MAYNB7K9",
            "VP_01HZX2A4Q3RAB6CDV0MAYNB7K9",
        ],
    )
    def test_invalid_strings_rejected(self, candidate: str) -> None:
        assert not is_profile_id(candidate)


class TestIsJobId:
    def test_real_id_recognised(self) -> None:
        assert is_job_id(generate_job_id())

    def test_profile_id_not_a_job_id(self) -> None:
        assert not is_job_id(generate_profile_id())
