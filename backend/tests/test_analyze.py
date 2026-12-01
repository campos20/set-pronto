"""Beat detection on a synthetic click track (librosa)."""

import numpy as np
import pytest


def test_click_track_bpm():
    import librosa

    sr, bpm, seconds = 22050, 120, 12
    y = np.zeros(sr * seconds, dtype=np.float32)
    click = librosa.clicks(times=[0], sr=sr, click_duration=0.02)
    for t in np.arange(0, seconds, 60 / bpm):
        i = int(t * sr)
        y[i : i + len(click)] += click[: len(y) - i]
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
    assert float(np.atleast_1d(tempo)[0]) == pytest.approx(bpm, rel=0.03)
    assert np.median(np.diff(beats)) == pytest.approx(0.5, abs=0.02)
