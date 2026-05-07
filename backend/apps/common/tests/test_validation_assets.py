"""Structural sanity tests for the Task 10 validation deliverables."""
from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]


# ---------------------------------------------------------------------------
# 10.1 perf
# ---------------------------------------------------------------------------

class TestPerfAssets:
    @pytest.fixture(scope="class")
    def locustfile(self) -> str:
        return (REPO_ROOT / "perf" / "locustfile.py").read_text(encoding="utf-8")

    @pytest.fixture(scope="class")
    def report(self) -> str:
        return (REPO_ROOT / "perf" / "report.py").read_text(encoding="utf-8")

    def test_metadata_user_targets_300ms_endpoints(self, locustfile: str) -> None:
        for endpoint in ("/voices/profiles", "/jobs", "/health"):
            assert endpoint in locustfile

    def test_sync_synth_user_uses_short_text(self, locustfile: str) -> None:
        assert "SHORT_TEXT" in locustfile
        assert "async_mode" in locustfile

    def test_async_user_polls_job(self, locustfile: str) -> None:
        assert "_wait_for_job" in locustfile
        assert "/jobs/" in locustfile

    def test_report_compares_p95_to_slo_targets(self, report: str) -> None:
        for target in ("300.0", "8_000.0", "25_000.0"):
            assert target in report


# ---------------------------------------------------------------------------
# 10.2 smoke
# ---------------------------------------------------------------------------

class TestSmokeAsset:
    @pytest.fixture(scope="class")
    def text(self) -> str:
        return (REPO_ROOT / "scripts" / "smoke" / "smoke.py").read_text(
            encoding="utf-8"
        )

    @pytest.mark.parametrize(
        "callable_name",
        [
            "check_backend_health",
            "check_worker_health",
            "check_blob_containers",
            "check_servicebus_queue",
        ],
    )
    def test_each_required_check_exists(self, text: str, callable_name: str) -> None:
        assert f"def {callable_name}" in text

    def test_exits_non_zero_on_failure(self, text: str) -> None:
        assert "return 0 if all" in text


# ---------------------------------------------------------------------------
# 10.3 E2E
# ---------------------------------------------------------------------------

class TestE2EAssets:
    @pytest.fixture(scope="class")
    def config(self) -> str:
        return (REPO_ROOT / "e2e" / "playwright.config.ts").read_text(
            encoding="utf-8"
        )

    def test_three_responsive_breakpoints_configured(self, config: str) -> None:
        # Requirement 11.7: 1280 / 768 / 375 viewports.
        assert "1280" in config
        assert "768" in config
        assert "iPhone 12" in config

    @pytest.mark.parametrize(
        "spec",
        [
            "tests/golden-path.spec.ts",
            "tests/upload-and-cancel.spec.ts",
            "tests/terms-modal.spec.ts",
        ],
    )
    def test_each_scenario_spec_exists(self, spec: str) -> None:
        assert (REPO_ROOT / "e2e" / spec).exists()

    def test_terms_modal_spec_blocks_until_checkbox(self) -> None:
        text = (
            REPO_ROOT / "e2e" / "tests" / "terms-modal.spec.ts"
        ).read_text(encoding="utf-8")
        assert "toBeDisabled" in text
        assert "toBeEnabled" in text


# ---------------------------------------------------------------------------
# 10.4 Security suite — sanity check that the dedicated test module exists.
# ---------------------------------------------------------------------------

class TestSecuritySuiteModule:
    def test_module_exists(self) -> None:
        assert (
            REPO_ROOT
            / "backend"
            / "apps"
            / "common"
            / "tests"
            / "test_security_suite.py"
        ).exists()
