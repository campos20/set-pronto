"""Loudness normalization: integrated loudness (ITU-R BS.1770 / EBU R128 via pyloudnorm), true peak
(4x oversampling, as BS.1770-4 recommends), a gain to reach the target, and a true-peak limiter.

Normalization is the *last* step (after separation, key/tempo and edits, which all change loudness).
With stems, the gain is computed on the song's mix and the very same gain curve is applied to every
stem (`gain_curve_for` + `apply_gain_curve`), never per stem.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

NORMALIZE_VERSION = 1
DEFAULT_TARGET_LUFS = -14.0
DEFAULT_TRUE_PEAK_DB = -1.0
MAX_GAIN_DB = 20.0  # never boost quiet material more than this (limiter would squash it)
OVERSAMPLE = 4
LOOKAHEAD_S = 0.005
RELEASE_S = 0.150
# Small safety margin so rounding/oversampling differences never put the output above the ceiling.
CEILING_MARGIN_DB = 0.1


def db_to_lin(db: float) -> float:
    return 10 ** (db / 20)


def lin_to_db(x: float) -> float:
    return 20 * math.log10(x) if x > 0 else -math.inf


def integrated_lufs(audio: np.ndarray, sample_rate: int) -> float:
    """Integrated loudness in LUFS (-inf for silence or audio shorter than one 400 ms block)."""
    import pyloudnorm

    if audio.shape[0] < int(0.4 * sample_rate):
        return -math.inf
    meter = pyloudnorm.Meter(sample_rate)
    value = float(meter.integrated_loudness(audio.astype(np.float64)))
    return value if math.isfinite(value) else -math.inf


PEAK_CHUNK = 1 << 18  # ~6 s at 44.1 kHz: keeps oversampling memory small on 8 GB machines
PEAK_PAD = 64  # input samples of context on each side (resample_poly's filter is ~10 samples)


def _oversampled_peaks(audio: np.ndarray) -> np.ndarray:
    """Per original sample: max |x| over channels and the OVERSAMPLE sub-samples around it.

    Computed in overlapping chunks so a whole song is never oversampled at once (4x float64 of a
    4-minute stereo song would be ~680 MB).
    """
    from scipy.signal import resample_poly

    n = audio.shape[0]
    out = np.empty(n, dtype=np.float64)
    for start in range(0, n, PEAK_CHUNK):
        end = min(n, start + PEAK_CHUNK)
        lo, hi = max(0, start - PEAK_PAD), min(n, end + PEAK_PAD)
        up = resample_poly(audio[lo:hi].astype(np.float64), OVERSAMPLE, 1, axis=0)
        peaks = np.abs(up).max(axis=1).reshape(hi - lo, OVERSAMPLE).max(axis=1)
        out[start:end] = peaks[start - lo : end - lo]
    return np.maximum(out, np.abs(audio).max(axis=1))


def true_peak_db(audio: np.ndarray) -> float:
    if audio.shape[0] == 0:
        return -math.inf
    return lin_to_db(float(_oversampled_peaks(audio).max()))


def _release(gain: np.ndarray, coef: float) -> np.ndarray:
    """Gain may drop instantly (already anticipated) but recovers slowly (no distortion)."""
    try:
        from numba import njit
    except ImportError:  # pragma: no cover - numba ships with librosa
        njit = None

    def loop(g: np.ndarray, a: float) -> np.ndarray:
        out = np.empty_like(g)
        prev = 1.0
        for i in range(g.shape[0]):
            target = g[i]
            smooth = prev * a + (1.0 - a) * target
            prev = target if target < smooth else smooth
            out[i] = prev
        return out

    fn = njit(cache=False)(loop) if njit else loop
    return fn(gain, coef)


def gain_curve_for(
    audio: np.ndarray, sample_rate: int, gain_db: float, ceiling_db: float
) -> np.ndarray:
    """Per-sample linear gain: the static gain, reduced wherever it would exceed the ceiling."""
    from scipy.ndimage import minimum_filter1d, uniform_filter1d

    static = db_to_lin(gain_db)
    ceiling = db_to_lin(ceiling_db - CEILING_MARGIN_DB)
    peaks = _oversampled_peaks(audio) * static
    with np.errstate(divide="ignore"):
        required = np.where(peaks > ceiling, ceiling / peaks, 1.0)
    if required.min() >= 1.0:
        return np.full(audio.shape[0], static, dtype=np.float64)
    look = max(1, round(LOOKAHEAD_S * sample_rate))
    # Every value averaged below is <= the requirement at the centre sample, so the smoothed gain
    # never exceeds what the peak needs (attack starts `look` samples before the peak).
    widened = minimum_filter1d(required, size=2 * look + 1, mode="nearest")
    smooth = uniform_filter1d(widened, size=look + 1, mode="nearest")
    smooth = np.minimum(smooth, widened.max())  # numeric safety
    coef = math.exp(-1.0 / (RELEASE_S * sample_rate))
    return static * _release(smooth, coef)


def apply_gain_curve(audio: np.ndarray, curve: np.ndarray) -> np.ndarray:
    return (audio.astype(np.float64) * curve[:, None]).astype(np.float32)


@dataclass(frozen=True)
class NormalizationResult:
    audio: np.ndarray
    lufs_before: float
    true_peak_before: float
    lufs_after: float
    true_peak_after: float
    gain_db: float
    # Per-sample linear gain that was applied: with stems, apply it to every stem
    # (`apply_gain_curve`) so they still sum to the normalized mix.
    curve: np.ndarray


def target_gain_db(lufs: float, target_lufs: float) -> float:
    if not math.isfinite(lufs):
        return 0.0  # silence: leave it alone
    return max(-60.0, min(MAX_GAIN_DB, target_lufs - lufs))


# Limiting lowers loudness; re-measure and add the missing gain (bounded) until within tolerance.
LIMIT_PASSES = 3
LOUDNESS_TOLERANCE_LU = 0.2


def _limited_gain(audio, sample_rate, target_lufs, true_peak_db_max):
    """Gain curve reaching the target after limiting. Returns (curve, gain_db, lufs_before)."""
    lufs = integrated_lufs(audio, sample_rate)
    gain = target_gain_db(lufs, target_lufs)
    curve = gain_curve_for(audio, sample_rate, gain, true_peak_db_max)
    if not math.isfinite(lufs):
        return curve, gain, lufs
    for _ in range(LIMIT_PASSES - 1):
        after = integrated_lufs(apply_gain_curve(audio, curve), sample_rate)
        short = target_lufs - after
        if short <= LOUDNESS_TOLERANCE_LU or gain >= MAX_GAIN_DB:
            break
        gain = min(MAX_GAIN_DB, gain + short)
        curve = gain_curve_for(audio, sample_rate, gain, true_peak_db_max)
    return curve, gain, lufs


def normalize(
    audio, sample_rate, target_lufs=DEFAULT_TARGET_LUFS, true_peak_db_max=DEFAULT_TRUE_PEAK_DB
) -> NormalizationResult:
    tp = true_peak_db(audio)
    curve, gain, lufs = _limited_gain(audio, sample_rate, target_lufs, true_peak_db_max)
    out = apply_gain_curve(audio, curve)
    return NormalizationResult(
        out, lufs, tp, integrated_lufs(out, sample_rate), true_peak_db(out), gain, curve
    )


def normalize_stems(
    mix: np.ndarray,
    stems: dict[str, np.ndarray],
    sample_rate: int,
    target_lufs: float = DEFAULT_TARGET_LUFS,
    true_peak_db_max: float = DEFAULT_TRUE_PEAK_DB,
) -> dict[str, np.ndarray]:
    """Same gain (computed on the mix) for every stem, so they still sum to the normalized mix."""
    curve, _, _ = _limited_gain(mix, sample_rate, target_lufs, true_peak_db_max)
    return {name: apply_gain_curve(audio, curve) for name, audio in stems.items()}
