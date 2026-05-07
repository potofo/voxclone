"""Tests for the Qwen3-TTS wrapper (Requirements 1.7, 3.3, 3.8, 4.2)."""
from __future__ import annotations

import io
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from app.tts import (
    SUPPORTED_LANGUAGES,
    Qwen3TTSWrapper,
    TtsModelLoadError,
    detect_attn_implementation,
)

# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class _FakeModel:
    """Minimal stand-in for ``qwen_tts.Qwen3TTSModel``."""

    def __init__(self) -> None:
        self.create_calls: list[dict[str, Any]] = []
        self.generate_calls: list[dict[str, Any]] = []

    def create_voice_clone_prompt(self, **kwargs: Any) -> dict[str, Any]:
        self.create_calls.append(kwargs)
        # Return a structurally valid voice profile dict.
        return {
            "items": [
                {
                    "ref_code": [0.0],
                    "ref_spk_embedding": [0.1] * 192,
                    "x_vector_only_mode": kwargs.get("x_vector_only", False),
                    "icl_mode": not kwargs.get("x_vector_only", False),
                    "ref_text": kwargs.get("ref_text"),
                }
            ]
        }

    def generate_voice_clone(self, **kwargs: Any) -> bytes:
        self.generate_calls.append(kwargs)
        # Return a tiny synthesised WAV payload (silence).
        buffer = io.BytesIO()
        sf.write(buffer, np.zeros(800, dtype=np.float32), 16_000, format="WAV")
        return buffer.getvalue()


def _wav_bytes(seconds: float = 0.2, *, rate: int = 16_000) -> bytes:
    samples = np.zeros(int(seconds * rate), dtype=np.float32)
    buffer = io.BytesIO()
    sf.write(buffer, samples, rate, format="WAV")
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Wrapper construction / model loading
# ---------------------------------------------------------------------------

class TestWrapperConstruction:
    def test_loads_model_via_injected_loader(self) -> None:
        loaded: dict[str, Any] = {}

        def loader(*, model_path: str, device: str, attn_implementation: str | None):
            loaded.update(
                model_path=model_path,
                device=device,
                attn_implementation=attn_implementation,
            )
            return _FakeModel()

        wrapper = Qwen3TTSWrapper(
            model_path="/models/qwen3-tts",
            device="cpu",
            model_loader=loader,
        )
        assert loaded == {
            "model_path": "/models/qwen3-tts",
            "device": "cpu",
            "attn_implementation": "eager",  # CPU device → flash-attn disabled
        }
        assert wrapper.is_ready

    def test_failing_loader_raises_load_error(self) -> None:
        def loader(**_kwargs):
            raise RuntimeError("cuda missing")

        with pytest.raises(TtsModelLoadError):
            Qwen3TTSWrapper(
                model_path="/m", device="cuda", model_loader=loader
            )


# ---------------------------------------------------------------------------
# create_voice_clone_prompt
# ---------------------------------------------------------------------------

class TestCreateVoiceClonePrompt:
    def test_normalises_audio_to_16k_mono_before_calling_model(
        self, tmp_path
    ) -> None:
        # Save a 44.1 kHz reference clip and verify the wrapper resamples.
        sig = (np.sin(np.linspace(0, 2 * np.pi * 100, 22_050)) * 0.5).astype(
            np.float32
        )
        ref_path = tmp_path / "ref.wav"
        sf.write(ref_path, sig, 44_100, format="WAV")

        fake = _FakeModel()
        wrapper = Qwen3TTSWrapper(
            model_path="/m", device="cpu", model_loader=lambda **_kw: fake
        )
        prompt = wrapper.create_voice_clone_prompt(
            ref_audio_path=str(ref_path),
            ref_text="hello",
            x_vector_only=False,
        )
        assert prompt["items"][0]["ref_text"] == "hello"
        # The model received a numpy array sampled at 16_000.
        call = fake.create_calls[-1]
        assert call["sample_rate"] == 16_000
        assert call["audio"].dtype.name == "float32"
        # Mono shape preserved.
        assert call["audio"].ndim == 1


# ---------------------------------------------------------------------------
# generate_voice_clone
# ---------------------------------------------------------------------------

class TestGenerateVoiceClone:
    def test_returns_wav_bytes(self, tmp_path) -> None:
        ref = tmp_path / "ref.wav"
        ref.write_bytes(_wav_bytes())
        fake = _FakeModel()
        wrapper = Qwen3TTSWrapper(
            model_path="/m", device="cpu", model_loader=lambda **_kw: fake
        )
        out = wrapper.generate_voice_clone(
            text="hello",
            ref_audio_path=str(ref),
            ref_text="ref text",
            language="Japanese",
        )
        assert out.startswith(b"RIFF")
        # Language was forwarded.
        assert fake.generate_calls[-1]["language"] == "Japanese"

    def test_default_language_auto(self, tmp_path) -> None:
        ref = tmp_path / "ref.wav"
        ref.write_bytes(_wav_bytes())
        fake = _FakeModel()
        wrapper = Qwen3TTSWrapper(
            model_path="/m", device="cpu", model_loader=lambda **_kw: fake
        )
        wrapper.generate_voice_clone(
            text="hi", ref_audio_path=str(ref), ref_text="r"
        )
        assert fake.generate_calls[-1]["language"] == "Auto"

    @pytest.mark.parametrize("lang", list(SUPPORTED_LANGUAGES))
    def test_each_supported_language_accepted(self, lang: str, tmp_path) -> None:
        ref = tmp_path / "ref.wav"
        ref.write_bytes(_wav_bytes())
        fake = _FakeModel()
        wrapper = Qwen3TTSWrapper(
            model_path="/m", device="cpu", model_loader=lambda **_kw: fake
        )
        wrapper.generate_voice_clone(
            text="hi", ref_audio_path=str(ref), ref_text="r", language=lang
        )
        assert fake.generate_calls[-1]["language"] == lang

    def test_unsupported_language_rejected(self, tmp_path) -> None:
        ref = tmp_path / "ref.wav"
        ref.write_bytes(_wav_bytes())
        wrapper = Qwen3TTSWrapper(
            model_path="/m", device="cpu", model_loader=lambda **_kw: _FakeModel()
        )
        with pytest.raises(ValueError, match="language"):
            wrapper.generate_voice_clone(
                text="hi", ref_audio_path=str(ref), ref_text="r", language="French"
            )

    def test_uses_voice_clone_prompt_directly_when_provided(self) -> None:
        fake = _FakeModel()
        wrapper = Qwen3TTSWrapper(
            model_path="/m", device="cpu", model_loader=lambda **_kw: fake
        )
        prompt = {"items": [{"ref_code": [0], "ref_spk_embedding": [0]}]}
        wrapper.generate_voice_clone(text="hi", voice_clone_prompt=prompt)
        call = fake.generate_calls[-1]
        assert call["voice_clone_prompt"] == prompt


# ---------------------------------------------------------------------------
# Flash-attn detection
# ---------------------------------------------------------------------------

class TestDetectAttnImplementation:
    def test_cpu_disables_flash_attn(self) -> None:
        assert detect_attn_implementation("cpu") == "eager"

    def test_cuda_with_no_torch_cuda_falls_back_to_eager(
        self, monkeypatch
    ) -> None:
        # Force the helper to think no GPU is available.
        monkeypatch.setattr("app.tts._cuda_capability", lambda: None)
        assert detect_attn_implementation("cuda") == "eager"

    def test_pre_ampere_cuda_disables_flash_attn(self, monkeypatch) -> None:
        monkeypatch.setattr("app.tts._cuda_capability", lambda: (7, 5))
        assert detect_attn_implementation("cuda") == "eager"

    def test_ampere_or_later_cuda_uses_flash_attn(self, monkeypatch) -> None:
        monkeypatch.setattr("app.tts._cuda_capability", lambda: (8, 0))
        assert detect_attn_implementation("cuda") == "flash_attention_2"
