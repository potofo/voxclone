"""FastAPI entry point and health endpoint (Requirements 1.6, 9.6).

The Backend API polls ``GET /health`` to decide whether to enqueue jobs and
to surface ``503 GPU_UNAVAILABLE`` to clients when the worker reports a GPU
problem. The endpoint deliberately exposes individual readiness flags
(``model_ready``, ``gpu_available``, ``queue_connected``) so the Backend can
distinguish between "still starting" and "GPU failure".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse


@dataclass
class HealthState:
    """Mutable readiness flags shared between worker startup and the health endpoint."""

    model_ready: bool = False
    gpu_available: bool = False
    queue_connected: bool = False
    device: str | None = None
    model_path: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------------
    # Mutators - called by worker bootstrap code at process start.
    # ------------------------------------------------------------------
    def mark_model_ready(self, *, device: str, model_path: str) -> None:
        self.model_ready = True
        self.device = device
        self.model_path = model_path
        if device == "cuda":
            self.gpu_available = True
        elif device == "cpu":
            # CPU mode is intentional; not a GPU failure.
            self.gpu_available = False

    def mark_gpu_unavailable(self, error: str) -> None:
        self.gpu_available = False
        self.error = error

    def mark_queue_ready(self) -> None:
        self.queue_connected = True

    def mark_queue_disconnected(self, error: str) -> None:
        self.queue_connected = False
        self.error = error

    # ------------------------------------------------------------------
    # Snapshot used by the endpoint.
    # ------------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        if not self.model_ready or self.queue_connected is False:
            status = (
                "starting"
                if not self.model_ready and self.error is None
                else "degraded"
            )
        elif self.device == "cuda" and not self.gpu_available:
            status = "degraded"
        else:
            status = "ready"

        return {
            "status": status,
            "model_ready": self.model_ready,
            "gpu_available": self.gpu_available,
            "queue_connected": self.queue_connected,
            "device": self.device,
            "model_path": self.model_path,
            "error": self.error,
            **self.metadata,
        }


def build_app(state: HealthState) -> FastAPI:
    app = FastAPI(title="qwen3-tts-inference", version="0.1.0")

    @app.get("/")
    def _root() -> RedirectResponse:
        return RedirectResponse(url="/health")

    @app.get("/health")
    def _health() -> JSONResponse:
        body = state.snapshot()
        http_status = 200 if body["status"] == "ready" else 503
        return JSONResponse(body, status_code=http_status)

    return app


# Module-level instance used by ``uvicorn app.main:app``.
state = HealthState()
app = build_app(state)


__all__ = ["HealthState", "app", "build_app", "state"]
