"""Tests for the FastAPI health endpoint (Requirements 1.6)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import HealthState, build_app


@pytest.fixture
def state() -> HealthState:
    return HealthState()


@pytest.fixture
def client(state: HealthState) -> TestClient:
    return TestClient(build_app(state))


class TestHealthEndpoint:
    def test_default_state_reports_not_ready(
        self, client: TestClient, state: HealthState
    ) -> None:
        response = client.get("/health")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "starting"
        assert body["model_ready"] is False
        assert body["gpu_available"] is False

    def test_ready_state_returns_200(
        self, client: TestClient, state: HealthState
    ) -> None:
        state.mark_model_ready(device="cpu", model_path="/m")
        state.mark_queue_ready()
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ready"
        assert body["model_ready"] is True
        assert body["queue_connected"] is True
        assert body["device"] == "cpu"

    def test_gpu_unavailable_signals_to_backend(
        self, client: TestClient, state: HealthState
    ) -> None:
        state.mark_model_ready(device="cuda", model_path="/m")
        state.mark_gpu_unavailable("CUDA out of memory")
        response = client.get("/health")
        # GPU-failure paths are user-visible in the body so Backend can map
        # them to 503 GPU_UNAVAILABLE for clients (Requirement 1.6).
        assert response.status_code == 503
        body = response.json()
        assert body["gpu_available"] is False
        assert body["status"] == "degraded"
        assert "CUDA out of memory" in body["error"]

    def test_queue_failure_marks_degraded(
        self, client: TestClient, state: HealthState
    ) -> None:
        state.mark_model_ready(device="cpu", model_path="/m")
        state.mark_queue_disconnected("connection refused")
        response = client.get("/health")
        assert response.status_code == 503
        body = response.json()
        assert body["queue_connected"] is False
        assert body["status"] == "degraded"


class TestRootRedirect:
    def test_root_redirects_to_health(self, client: TestClient) -> None:
        response = client.get("/", follow_redirects=False)
        assert response.status_code == 307
        assert response.headers["Location"] == "/health"
