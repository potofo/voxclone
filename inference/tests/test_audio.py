"""Tests for reference audio normalisation (Requirements 1.7)."""
from __future__ import annotations

import io

import numpy as np
import pytest
import soundfile as sf

from app.audio import TARGET_SAMPLE_RATE, normalise_for_inference


def _wav_bytes(samples: np.ndarray, *, sample_rate: int) -> bytes:
    buffer = io.BytesIO()
    sf.write(buffer, samples, sample_rate, format="WAV", subtype="FLOAT")
    return buffer.getvalue()


def _sine(seconds: float, *, frequency: int, sample_rate: int) -> np.ndarray:
    t = np.arange(int(seconds * sample_rate)) / sample_rate
    return np.sin(2 * np.pi * frequency * t).astype(np.float32)


class TestNormaliseForInference:
    def test_returns_mono_16k_for_mono_16k_input(self) -> None:
        sig = _sine(seconds=0.5, frequency=440, sample_rate=16_000)
        result = normalise_for_inference(_wav_bytes(sig, sample_rate=16_000))
        assert result.sample_rate == TARGET_SAMPLE_RATE
        assert result.samples.ndim == 1
        assert pytest.approx(result.duration_seconds, rel=0.05) == 0.5

    def test_mixes_stereo_to_mono(self) -> None:
        left = _sine(0.5, frequency=440, sample_rate=16_000)
        right = _sine(0.5, frequency=880, sample_rate=16_000)
        stereo = np.stack([left, right], axis=1)
        result = normalise_for_inference(_wav_bytes(stereo, sample_rate=16_000))
        assert result.samples.ndim == 1
        assert result.samples.shape[0] == left.shape[0]
        # Mono channel is the average of the two channels.
        np.testing.assert_allclose(result.samples, (left + right) / 2, atol=1e-3)

    def test_resamples_44100_to_16000(self) -> None:
        sig = _sine(seconds=0.5, frequency=440, sample_rate=44_100)
        result = normalise_for_inference(_wav_bytes(sig, sample_rate=44_100))
        assert result.sample_rate == TARGET_SAMPLE_RATE
        # Duration is preserved across resampling.
        expected_len = int(0.5 * TARGET_SAMPLE_RATE)
        assert abs(result.samples.shape[0] - expected_len) <= 5

    def test_returns_float32(self) -> None:
        sig = _sine(seconds=0.1, frequency=440, sample_rate=16_000)
        result = normalise_for_inference(_wav_bytes(sig, sample_rate=16_000))
        assert result.samples.dtype == np.float32

    def test_handles_int16_pcm_input(self) -> None:
        sig_float = _sine(seconds=0.1, frequency=440, sample_rate=16_000)
        buffer = io.BytesIO()
        sf.write(buffer, sig_float, 16_000, format="WAV", subtype="PCM_16")
        result = normalise_for_inference(buffer.getvalue())
        assert result.sample_rate == TARGET_SAMPLE_RATE
        assert result.samples.min() > -1.05
        assert result.samples.max() < 1.05
