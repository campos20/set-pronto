import math

import numpy as np
import pytest

from set_pronto.audio import loudness as L

SR = 48000


def sine(freq=997, seconds=5, amp=1.0, channels=2, sr=SR):
    t = np.arange(int(seconds * sr)) / sr
    x = (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    return np.stack([x] * channels, 1)


def test_reference_tone_loudness():
    # BS.1770: a full-scale 997 Hz sine in one channel reads -3.01 LUFS; both channels add +3 dB.
    assert L.integrated_lufs(sine(channels=1), SR) == pytest.approx(-3.01, abs=0.05)
    assert L.integrated_lufs(sine(channels=2), SR) == pytest.approx(0.0, abs=0.05)
    assert L.integrated_lufs(sine(amp=0.1), SR) == pytest.approx(-20.0, abs=0.05)


def test_true_peak_catches_inter_sample_peaks():
    # fs/4 sine sampled at 45° phase: every sample is ±0.707 but the waveform reaches 1.0.
    n = np.arange(SR)
    x = np.sin(2 * np.pi * (SR / 4) * n / SR + np.pi / 4).astype(np.float32)
    audio = np.stack([x, x], 1)
    assert 20 * math.log10(np.abs(audio).max()) == pytest.approx(-3.01, abs=0.01)
    # The oversampling filter's ripple makes the meter over-read slightly (the safe direction).
    assert 0.0 <= L.true_peak_db(audio) <= 0.2


def test_quiet_song_is_raised_to_target():
    r = L.normalize(sine(amp=0.05), SR, -14, -1)
    assert r.lufs_before == pytest.approx(-26.0, abs=0.1)
    assert r.gain_db == pytest.approx(12.0, abs=0.1)
    assert r.lufs_after == pytest.approx(-14.0, abs=0.1)
    assert r.true_peak_after <= -1.0


def test_loud_peaky_song_is_limited_under_the_ceiling():
    # Quiet bed plus sharp transients: reaching -14 LUFS needs gain that would clip the peaks.
    rng = np.random.default_rng(0)
    audio = (0.08 * rng.standard_normal((SR * 6, 2))).astype(np.float32)
    audio[:: SR // 2] = 0.99
    r = L.normalize(audio, SR, -14, -1)
    assert r.true_peak_after <= -1.0
    # Limiting costs loudness; the makeup passes bring it back to the target.
    assert r.lufs_after == pytest.approx(-14.0, abs=L.LOUDNESS_TOLERANCE_LU)


def test_loud_song_is_turned_down():
    r = L.normalize(sine(amp=0.9), SR, -14, -1)
    assert r.gain_db < 0
    assert r.lufs_after == pytest.approx(-14.0, abs=0.1)


def test_silence_is_left_alone():
    r = L.normalize(np.zeros((SR * 2, 2), dtype=np.float32), SR)
    assert r.gain_db == 0 and not np.any(r.audio)


def test_stems_get_the_mix_gain_not_their_own():
    rng = np.random.default_rng(1)
    drums = (0.3 * rng.standard_normal((SR * 4, 2))).astype(np.float32)
    bass = sine(110, 4, 0.05)
    mix = drums + bass
    out = L.normalize_stems(mix, {"drums": drums, "bass": bass}, SR)
    # Stems keep their balance and still sum to the normalized mix.
    np.testing.assert_allclose(out["drums"] + out["bass"], L.normalize(mix, SR).audio, atol=1e-4)
    ratio_before = np.abs(drums).mean() / np.abs(bass).mean()
    ratio_after = np.abs(out["drums"]).mean() / np.abs(out["bass"]).mean()
    assert ratio_after == pytest.approx(ratio_before, rel=0.02)


def test_chunked_true_peak_matches_whole_signal(monkeypatch):
    rng = np.random.default_rng(2)
    audio = (0.5 * rng.standard_normal((50_000, 2))).astype(np.float32)
    whole = L._oversampled_peaks(audio)
    monkeypatch.setattr(L, "PEAK_CHUNK", 4096)
    np.testing.assert_allclose(L._oversampled_peaks(audio), whole, rtol=1e-6, atol=1e-7)
