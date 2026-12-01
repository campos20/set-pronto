import numpy as np
import pytest
import soundfile as sf

from set_pronto.audio.stretch import ProgressParser, build_command, needs_stretch, stretch
from set_pronto.core.errors import AppError
from tests.conftest import has_tool


def test_command_for_pitch_and_tempo(tmp_path):
    cmd = build_command("rb", tmp_path / "i.wav", tmp_path / "o.wav", -2, 1.1, True)
    assert cmd[:3] == ["rb", "-3", "--centre-focus"]
    assert cmd[3:5] == ["-T", "1.100000"] and cmd[5:7] == ["-p", "-2.0000"] and "-F" in cmd
    fast = build_command("rb", tmp_path / "i.wav", tmp_path / "o.wav", 0, 0.9, True, "fast")
    assert fast[1] == "-2" and "-p" not in fast and "-F" not in fast


@pytest.mark.parametrize("pitch,tempo", [(13, 1), (0, 0.4), (0, 1.6)])
def test_out_of_range_is_refused(tmp_path, pitch, tempo):
    with pytest.raises(AppError):
        build_command("rb", tmp_path / "i", tmp_path / "o", pitch, tempo, True)


def test_needs_stretch():
    assert not needs_stretch(0, 1.0)
    assert needs_stretch(-1, 1.0) and needs_stretch(0, 0.95)


def test_progress_spans_both_passes():
    seen = []
    p = ProgressParser(seen.append)
    for line in ["Pass 1: Studying...", "0% ", "50% ", "100% ", "Pass 2: Processing...", "50% "]:
        p.feed(line)
    assert seen == [0.25, 0.5, 0.75]


def sine(path, freq, seconds=3, sr=44100):
    t = np.arange(seconds * sr) / sr
    x = (0.5 * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    sf.write(path, np.stack([x, x], 1), sr, subtype="FLOAT")


def dominant_freq(path):
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    mono = data[sr // 2 : -sr // 2, 0]  # skip edges
    spectrum = np.abs(np.fft.rfft(mono * np.hanning(len(mono))))
    return np.fft.rfftfreq(len(mono), 1 / sr)[spectrum.argmax()]


@pytest.mark.skipif(not has_tool("rubberband"), reason="rubberband binary not available")
def test_real_pitch_and_tempo(tmp_path):
    src = tmp_path / "a440.wav"
    sine(src, 440)
    up = tmp_path / "up.wav"
    seen = []
    stretch(src, up, 2, 1.0, True, progress=seen.append)
    assert dominant_freq(up) == pytest.approx(440 * 2 ** (2 / 12), rel=0.01)  # ≈ 493.9 Hz
    assert seen and seen[-1] == pytest.approx(1.0)

    faster = tmp_path / "faster.wav"
    stretch(src, faster, 0, 1.25, True)
    assert sf.info(faster).duration == pytest.approx(3 / 1.25, abs=0.02)
    # Key preserved. (The R2 "fast" engine measured 6-26 cents flat here, so the app uses R3.)
    assert dominant_freq(faster) == pytest.approx(440, rel=0.005)
