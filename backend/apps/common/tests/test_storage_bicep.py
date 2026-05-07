"""Structural sanity check on infra/modules/storage.bicep (Requirements 4.3, 5.5, 10.1-10.4).

Bicep CLI is not always available locally; we lint the module by reading the
source file and asserting the rules / containers / soft-delete settings match
design.md. This catches accidental drift even without the Azure tooling.
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
BICEP = REPO_ROOT / "infra" / "modules" / "storage.bicep"


@pytest.fixture(scope="module")
def bicep_text() -> str:
    return BICEP.read_text(encoding="utf-8")


class TestStorageBicepShape:
    def test_file_exists(self) -> None:
        assert BICEP.exists(), f"expected bicep module at {BICEP}"

    def test_declares_three_containers(self, bicep_text: str) -> None:
        for container in ("profiles", "outputs", "tmp"):
            assert f"name: {container}Container" in bicep_text or (
                f"'{container}'" in bicep_text
            ), f"missing container declaration for {container}"

    def test_soft_delete_30_days_enabled(self, bicep_text: str) -> None:
        assert "deleteRetentionPolicy" in bicep_text
        assert "containerDeleteRetentionPolicy" in bicep_text
        assert "profilesSoftDeleteDays int = 30" in bicep_text

    def test_tmp_lifecycle_rule_deletes_within_an_hour(self, bicep_text: str) -> None:
        assert "delete-tmp-after-1h" in bicep_text
        # ~ 1h = 0.042 days. The Azure schema expects a JSON number so we use
        # ``json('0.042')`` to bypass the int param type.
        assert "json('0.042')" in bicep_text

    def test_outputs_lifecycle_rule_deletes_after_seven_days(
        self, bicep_text: str
    ) -> None:
        assert "delete-outputs-after-7d" in bicep_text
        assert "daysAfterCreationGreaterThan: 7" in bicep_text

    def test_https_only_and_tls_1_2_minimum(self, bicep_text: str) -> None:
        assert "supportsHttpsTrafficOnly: true" in bicep_text
        assert "minimumTlsVersion: 'TLS1_2'" in bicep_text

    def test_blob_public_access_disabled(self, bicep_text: str) -> None:
        assert "allowBlobPublicAccess: false" in bicep_text
