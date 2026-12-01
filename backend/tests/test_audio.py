import json

import numpy as np
import soundfile as sf

from set_pronto.library.audio import PEAKS_PER_SECOND, compute_peaks, probe, write_peaks


def test_compute_peaks_min_max_per_bucket():
    sr = PEAKS_PER_SECOND * 4  # 4 samples per bucket
    samples = np.array([0, 0.5, -0.25, 0.1, 1.5, -2, 0, 0, 0.3], dtype=np.float32)
    assert compute_peaks(samples, sr) == [-0.25, 0.5, -1.0, 1.0]  # clipped, remainder dropped


def test_probe_and_peaks_from_wav(tmp_path):
    sr = 8000
    x = np.sin(2 * np.pi * 440 * np.arange(2 * sr) / sr).astype(np.float32) * 0.5
    path = tmp_path / "t.wav"
    sf.write(path, np.stack([x, x], 1), sr)
    info = probe(path)
    assert (info.sample_rate, info.channels) == (sr, 2)
    assert abs(info.duration_s - 2.0) < 1e-6
    write_peaks(path, tmp_path / "p.json")
    data = json.loads((tmp_path / "p.json").read_text())
    assert len(data["data"]) == 2 * 2 * PEAKS_PER_SECOND
    assert max(data["data"]) <= 0.5 + 1e-3 and min(data["data"]) >= -0.5 - 1e-3


def test_excerpt_without_ffmpeg(tmp_path, monkeypatch):
    from set_pronto.library import audio as audio_mod

    monkeypatch.setattr(audio_mod, "find_tool", lambda name: None)  # no ffmpeg at all
    sr = 8000
    x = np.arange(5 * sr, dtype=np.float32) / (5 * sr)
    src = tmp_path / "ramp.wav"
    sf.write(src, np.stack([x, x], 1), sr, subtype="FLOAT")
    out = audio_mod.extract_excerpt(src, tmp_path / "cut.wav", 1.0, 2.0)
    data, out_sr = sf.read(out, dtype="float32", always_2d=True)
    assert out_sr == sr and data.shape == (2 * sr, 2)
    assert abs(data[0, 0] - x[sr]) < 1e-6
