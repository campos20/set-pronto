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


@pytest.mark.parametrize("sr", [22050, 44100, 48000])
def test_decoded_audio_is_at_the_analysis_rate(tmp_path, sr):
    """WAV/MP3 decode at their own rate: beats and chords must still see 22050 Hz (else every
    time doubles on a 44.1 kHz file)."""
    import soundfile as sf

    from set_pronto.jobs.handlers.analyze import SAMPLE_RATE, decode_mono_at

    path = tmp_path / "a.wav"
    sf.write(path, np.zeros((sr * 2, 2), dtype=np.float32), sr)
    assert len(decode_mono_at(path, SAMPLE_RATE)) == pytest.approx(2 * SAMPLE_RATE, abs=2)
