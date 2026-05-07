"""Reference-audio normalisation utilities (Requirements 1.7).

The Qwen3-TTS model expects 16 kHz mono float32 input. This module reads the
raw upload, mixes multi-channel audio down to mono, and resamples to 16 kHz
using the high-quality polyphase filter from SciPy when available, falling
back to a pure-NumPy linear resampler otherwise.
"""
from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
import soundfile as sf

TARGET_SAMPLE_RATE = 16_000


@dataclass(frozen=True)
class NormalisedAudio:
    samples: np.ndarray  # 1-D float32, in [-1, 1]
    sample_rate: int  # always TARGET_SAMPLE_RATE
    duration_seconds: float


def normalise_for_inference(payload: bytes) -> NormalisedAudio:
    """Return mono 16 kHz float32 samples for ``payload``."""
    data, sr = sf.read(io.BytesIO(payload), dtype="float32", always_2d=True)
    mono = _mixdown_to_mono(data)
    resampled = _resample(mono, src_rate=sr, dst_rate=TARGET_SAMPLE_RATE)
    return NormalisedAudio(
        samples=resampled.astype(np.float32, copy=False),
        sample_rate=TARGET_SAMPLE_RATE,
        duration_seconds=len(resampled) / float(TARGET_SAMPLE_RATE),
    )


def _mixdown_to_mono(data: np.ndarray) -> np.ndarray:
    if data.ndim == 1:
        return data
    return data.mean(axis=1)


def _resample(samples: np.ndarray, *, src_rate: int, dst_rate: int) -> np.ndarray:
    if src_rate == dst_rate:
        return samples
    try:
        from scipy.signal import resample_poly  # type: ignore[import-not-found]
    except ImportError:
        return _linear_resample(samples, src_rate=src_rate, dst_rate=dst_rate)
    from math import gcd

    g = gcd(src_rate, dst_rate)
    return resample_poly(samples, dst_rate // g, src_rate // g)


def _linear_resample(
    samples: np.ndarray, *, src_rate: int, dst_rate: int
) -> np.ndarray:
    """Pure-NumPy linear-interpolation fallback when SciPy is unavailable."""
    if len(samples) == 0:
        return samples
    duration = len(samples) / src_rate
    target_len = round(duration * dst_rate)
    src_indices = np.linspace(0, len(samples) - 1, target_len, dtype=np.float64)
    return np.interp(src_indices, np.arange(len(samples)), samples).astype(np.float32)


__all__ = [
    "TARGET_SAMPLE_RATE",
    "NormalisedAudio",
    "normalise_for_inference",
]
