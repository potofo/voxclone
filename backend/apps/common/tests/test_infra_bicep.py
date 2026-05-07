"""Structural sanity checks on infra/* (Requirements 8.1, 8.5, 9.5-9.8).

Bicep CLI is not always available locally; we lint the templates by reading
the source files and asserting the modules / scaling rules / secret
references match design.md and tasks.md. Catches accidental drift even
without the Azure tooling.
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
INFRA = REPO_ROOT / "infra"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# main.bicep composition
# ---------------------------------------------------------------------------

class TestMainBicep:
    @pytest.fixture(scope="class")
    def text(self) -> str:
        return _read(INFRA / "main.bicep")

    def test_targets_subscription_scope(self, text: str) -> None:
        assert "targetScope = 'subscription'" in text

    def test_environment_param_constrained_to_dev_stg_prod(self, text: str) -> None:
        assert "@allowed(['dev', 'stg', 'prod'])" in text

    @pytest.mark.parametrize(
        "module",
        [
            "modules/observability.bicep",
            "modules/storage.bicep",
            "modules/keyvault.bicep",
            "modules/servicebus.bicep",
            "modules/postgres.bicep",
            "modules/acr.bicep",
            "modules/aca-environment.bicep",
            "modules/aca-app.bicep",
            "modules/frontdoor.bicep",
        ],
    )
    def test_includes_each_module(self, text: str, module: str) -> None:
        assert module in text, f"main.bicep should reference {module}"

    def test_includes_three_container_apps(self, text: str) -> None:
        for app in ("aca-backend", "aca-inference", "aca-frontend"):
            assert app in text, f"main.bicep is missing {app}"

    def test_secrets_routed_through_keyvault(self, text: str) -> None:
        # Secrets are populated via Key Vault module, never inlined.
        assert "django-secret-key" in text
        assert "jwt-signing-key" in text
        assert "postgres-password" in text
        assert "inference-callback-token" in text


# ---------------------------------------------------------------------------
# Container Apps scaling
# ---------------------------------------------------------------------------

class TestAcaApps:
    @pytest.fixture(scope="class")
    def main_text(self) -> str:
        return _read(INFRA / "main.bicep")

    @pytest.fixture(scope="class")
    def app_module(self) -> str:
        return _read(INFRA / "modules" / "aca-app.bicep")

    def test_backend_scales_via_http_with_max_10(self, main_text: str) -> None:
        # The backend block configures HTTP scaling and max 10 replicas.
        backend_section = main_text.split("module backendApp")[1].split("module ")[0]
        assert "scaleType: 'http'" in backend_section
        assert "maxReplicas: 10" in backend_section

    def test_inference_uses_servicebus_keda_with_min_zero(self, main_text: str) -> None:
        infer = main_text.split("module inferenceApp")[1].split("module ")[0]
        assert "scaleType: 'servicebus'" in infer
        assert "minReplicas: 0" in infer
        assert "Consumption-GPU" in infer

    def test_frontend_max_5(self, main_text: str) -> None:
        front = main_text.split("module frontendApp")[1].split("module ")[0]
        assert "maxReplicas: 5" in front

    def test_app_module_supports_both_scaler_types(self, app_module: str) -> None:
        assert "scaleType string = 'http'" in app_module
        assert "azure-servicebus" in app_module
        assert "concurrentRequests" in app_module

    def test_app_module_uses_system_assigned_identity(
        self, app_module: str
    ) -> None:
        # System-assigned identity is required so the app can read secrets
        # from Key Vault without long-lived credentials (Requirements 9.x).
        assert "type: 'SystemAssigned'" in app_module

    def test_app_module_pulls_secrets_from_keyvault(
        self, app_module: str
    ) -> None:
        assert "keyVaultUrl:" in app_module
        assert "secrets/" in app_module


# ---------------------------------------------------------------------------
# Observability (Log Analytics + 90-day retention)
# ---------------------------------------------------------------------------

class TestObservability:
    @pytest.fixture(scope="class")
    def text(self) -> str:
        return _read(INFRA / "modules" / "observability.bicep")

    def test_default_retention_is_90_days(self, text: str) -> None:
        assert "retentionDays int = 90" in text

    def test_creates_app_insights_linked_to_workspace(self, text: str) -> None:
        assert "Microsoft.Insights/components" in text
        assert "WorkspaceResourceId: workspace.id" in text


# ---------------------------------------------------------------------------
# Front Door + WAF
# ---------------------------------------------------------------------------

class TestFrontDoor:
    @pytest.fixture(scope="class")
    def text(self) -> str:
        return _read(INFRA / "modules" / "frontdoor.bicep")

    def test_waf_policy_enforced_in_prevention_mode(self, text: str) -> None:
        assert "FrontDoorWebApplicationFirewallPolicies" in text
        assert "mode: 'Prevention'" in text

    def test_owasp_default_rule_set_attached(self, text: str) -> None:
        assert "Microsoft_DefaultRuleSet" in text

    def test_routes_force_https(self, text: str) -> None:
        assert "httpsRedirect: 'Enabled'" in text
        assert "supportedProtocols: ['Https']" in text


# ---------------------------------------------------------------------------
# Key Vault
# ---------------------------------------------------------------------------

class TestKeyVault:
    @pytest.fixture(scope="class")
    def text(self) -> str:
        return _read(INFRA / "modules" / "keyvault.bicep")

    def test_uses_rbac_authorisation(self, text: str) -> None:
        assert "enableRbacAuthorization: true" in text

    def test_purge_protection_enabled(self, text: str) -> None:
        assert "enablePurgeProtection: true" in text

    def test_soft_delete_30_days(self, text: str) -> None:
        assert "softDeleteRetentionInDays: 30" in text


# ---------------------------------------------------------------------------
# Service Bus queue (matches the worker's ``tts-jobs`` contract)
# ---------------------------------------------------------------------------

class TestServiceBus:
    @pytest.fixture(scope="class")
    def text(self) -> str:
        return _read(INFRA / "modules" / "servicebus.bicep")

    def test_queue_named_tts_jobs(self, text: str) -> None:
        assert "queueName string = 'tts-jobs'" in text

    def test_dead_lettering_on_expiration(self, text: str) -> None:
        assert "deadLetteringOnMessageExpiration: true" in text

    def test_max_delivery_count_3(self, text: str) -> None:
        assert "maxDeliveryCount: 3" in text


# ---------------------------------------------------------------------------
# Parameter files
# ---------------------------------------------------------------------------

class TestParameterFiles:
    @pytest.mark.parametrize("env", ["dev", "stg", "prod"])
    def test_each_env_param_file_exists(self, env: str) -> None:
        path = INFRA / "parameters" / f"{env}.bicepparam"
        assert path.exists(), f"missing parameter file: {path}"

    @pytest.mark.parametrize("env", ["dev", "stg", "prod"])
    def test_param_file_uses_environment_variables_for_secrets(
        self, env: str
    ) -> None:
        text = _read(INFRA / "parameters" / f"{env}.bicepparam")
        # Secrets are sourced from environment variables, never literals.
        for var in (
            "POSTGRES_ADMIN_PASSWORD",
            "DJANGO_SECRET_KEY",
            "JWT_SIGNING_KEY",
            "INFERENCE_CALLBACK_TOKEN",
        ):
            assert var in text


# ---------------------------------------------------------------------------
# CI / CD workflows
# ---------------------------------------------------------------------------

class TestCiPipeline:
    @pytest.fixture(scope="class")
    def text(self) -> str:
        return _read(REPO_ROOT / ".github" / "workflows" / "ci.yml")

    def test_runs_backend_lint_and_tests(self, text: str) -> None:
        assert "uv run ruff check" in text
        assert "uv run pytest" in text

    def test_runs_frontend_lint_typecheck_and_tests(self, text: str) -> None:
        assert "npm run lint" in text
        assert "npm run typecheck" in text
        assert "npm test" in text

    def test_runs_inference_tests_excluding_gpu_marker(self, text: str) -> None:
        assert 'not gpu' in text

    def test_includes_bicep_lint_job(self, text: str) -> None:
        assert "az bicep build" in text


class TestDeployPipeline:
    @pytest.fixture(scope="class")
    def text(self) -> str:
        return _read(REPO_ROOT / ".github" / "workflows" / "deploy.yml")

    def test_uses_oidc_for_azure_login(self, text: str) -> None:
        # Federated identity, not long-lived service-principal secrets.
        assert "id-token: write" in text
        assert "azure/login@v2" in text

    def test_pushes_three_container_images(self, text: str) -> None:
        for image in ("backend:", "inference:", "frontend:"):
            assert image in text

    def test_runs_health_smoke_after_deploy(self, text: str) -> None:
        assert "/health" in text
