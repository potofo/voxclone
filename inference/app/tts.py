"""Qwen3-TTS model wrapper (Requirements 1.7, 3.3, 3.8, 4.2).

Responsibilities:

* Load the upstream ``Qwen3TTSModel`` once, with the right
  ``attn_implementation`` for the available GPU. Pre-Ampere cards (compute
  capability < 8.0) get ``eager`` attention because they cannot run
  ``flash-attn`` kernels.
* Convert reference audio uploads to the 16 kHz mono float32 representation
  the model expects (delegated to :mod:`app.audio`).
* Expose ``create_voice_clone_prompt`` and ``generate_voice_clone`` with the
  signatures used by the worker dispatch loop.

The actual model loader is injected so unit tests can substitute a fake;
production code constructs the wrapper via :py:meth:`Qwen3TTSWrapper.from_settings`,
which wires in the real ``qwen_tts.Qwen3TTSModel`` constructor.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.audio import normalise_for_inference

SUPPORTED_LANGUAGES: tuple[str, ...] = (
    "Auto",
    "Japanese",
    "English",
    "Chinese",
    "Korean",
)

ModelLoader = Callable[..., Any]


class TtsModelLoadError(RuntimeError):
    """Raised when the upstream model fails to load."""


def _cuda_capability() -> tuple[int, int] | None:
    """Return ``(major, minor)`` compute capability of the current GPU.

    Wrapped in a function so tests can monkeypatch it without importing
    torch.
    """
    try:
        import torch  # local import to keep the module importable on CPU-only hosts
    except ImportError:  # pragma: no cover - torch is a hard dep in production
        return None
    if not torch.cuda.is_available():
        return None
    try:
        return torch.cuda.get_device_capability(0)
    except RuntimeError:  # pragma: no cover - GPU present but uninitialised
        return None


def detect_attn_implementation(device: str) -> str:
    """Return ``flash_attention_2`` only when the GPU is Ampere or newer."""
    if device != "cuda":
        return "eager"
    capability = _cuda_capability()
    if capability is None:
        return "eager"
    major, _ = capability
    return "flash_attention_2" if major >= 8 else "eager"


def _default_model_loader(
    *, model_path: str, device: str, attn_implementation: str
) -> Any:  # pragma: no cover - exercised only when qwen_tts is installed
    from qwen_tts import Qwen3TTSModel  # type: ignore[import-not-found]

    return Qwen3TTSModel(
        model_path=model_path,
        device=device,
        attn_implementation=attn_implementation,
    )


class Qwen3TTSWrapper:
    """High-level wrapper around the upstream Qwen3-TTS model."""

    def __init__(
        self,
        *,
        model_path: str,
        device: str = "cuda",
        model_loader: ModelLoader | None = None,
    ) -> None:
        loader = model_loader or _default_model_loader
        attn = detect_attn_implementation(device)
        try:
            self._model = loader(
                model_path=model_path,
                device=device,
                attn_implementation=attn,
            )
        except Exception as exc:
            raise TtsModelLoadError(
                f"failed to load Qwen3-TTS model from {model_path}: {exc}"
            ) from exc
        self.model_path = model_path
        self.device = device
        self.attn_implementation = attn

    @property
    def is_ready(self) -> bool:
        return self._model is not None

    # ------------------------------------------------------------------
    @classmethod
    def from_settings(cls, settings: Any) -> Qwen3TTSWrapper:
        return cls(
            model_path=str(settings.qwen3_tts_model_path),
            device=settings.inference_device,
        )

    # ------------------------------------------------------------------
    # create_voice_clone_prompt
    # ------------------------------------------------------------------
    def create_voice_clone_prompt(
        self,
        *,
        ref_audio_path: str,
        ref_text: str | None,
        x_vector_only: bool = False,
    ) -> dict[str, Any]:
        audio = self._read_and_normalise(ref_audio_path)
        return self._model.create_voice_clone_prompt(
            audio=audio.samples,
            sample_rate=audio.sample_rate,
            ref_text=ref_text,
            x_vector_only=x_vector_only,
        )

    # ------------------------------------------------------------------
    # generate_voice_clone
    # ------------------------------------------------------------------
    def generate_voice_clone(
        self,
        *,
        text: str,
        voice_clone_prompt: dict[str, Any] | None = None,
        ref_audio_path: str | None = None,
        ref_text: str | None = None,
        x_vector_only: bool = False,
        language: str = "Auto",
    ) -> bytes:
        if language not in SUPPORTED_LANGUAGES:
            raise ValueError(
                f"unsupported language: {language!r}. "
                f"Supported: {SUPPORTED_LANGUAGES}"
            )
        kwargs: dict[str, Any] = {
            "text": text,
            "language": language,
            "x_vector_only": x_vector_only,
        }
        if voice_clone_prompt is not None:
            kwargs["voice_clone_prompt"] = voice_clone_prompt
        else:
            if ref_audio_path is None:
                raise ValueError(
                    "voice_clone_prompt or ref_audio_path is required"
                )
            audio = self._read_and_normalise(ref_audio_path)
            kwargs["audio"] = audio.samples
            kwargs["sample_rate"] = audio.sample_rate
            kwargs["ref_text"] = ref_text
        return self._model.generate_voice_clone(**kwargs)

    # ------------------------------------------------------------------
    def _read_and_normalise(self, path: str):
        payload = Path(path).read_bytes()
        return normalise_for_inference(payload)


__all__ = [
    "SUPPORTED_LANGUAGES",
    "Qwen3TTSWrapper",
    "TtsModelLoadError",
    "detect_attn_implementation",
]
