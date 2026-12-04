import numpy as np
import pytest
import soundfile as sf

from set_pronto.audio.mix import mix_files
from set_pronto.library.pipeline import Settings, parse_volumes

SR = 8000


def write(path, x):
    sf.write(path, x, SR, subtype="FLOAT")
    return path


def test_mix_sums_stems_at_their_volumes(tmp_path, monkeypatch):
    monkeypatch.setattr("set_pronto.audio.mix.BLOCK", 1000)  # several blocks
    rng = np.random.default_rng(0)
    a = (0.1 * rng.standard_normal((2500, 2))).astype(np.float32)
    b = (0.1 * rng.standard_normal((2490, 2))).astype(np.float32)  # a few samples shorter
    c = (0.1 * rng.standard_normal((2500, 2))).astype(np.float32)
    out = mix_files(
        [
            (write(tmp_path / "a.wav", a), 1.0),
            (write(tmp_path / "b.wav", b), 0.5),
            (write(tmp_path / "c.wav", c), 0.0),
        ],
        tmp_path / "mix.wav",
    )
    mix, sr = sf.read(out, dtype="float32", always_2d=True)
    expected = a.copy()
    expected[:2490] += 0.5 * b
    assert sr == SR and mix.shape == (2500, 2)
    assert np.allclose(mix, expected, atol=1e-6)
    assert not list(tmp_path.glob("*.tmp.wav"))


def test_mix_upmixes_mono_stems(tmp_path):
    mono = np.full(100, 0.25, dtype=np.float32)
    stereo = np.zeros((100, 2), dtype=np.float32)
    out = mix_files(
        [(write(tmp_path / "m.wav", mono), 1.0), (write(tmp_path / "s.wav", stereo), 1.0)],
        tmp_path / "mix.wav",
    )
    mix, _ = sf.read(out, always_2d=True)
    assert mix.shape == (100, 2) and np.allclose(mix, 0.25)


def test_volumes_are_clamped_and_old_payloads_still_parse():
    assert parse_volumes('{"drums": 5, "bass": -1, "x": "loud"}') == {"drums": 2.0, "bass": 0.0}
    assert parse_volumes("not json") == {} and parse_volumes(None) == {}
    # Render jobs queued by a version without stems carry no volumes.
    s = Settings(
        source_sha256="s",
        source_ext=".wav",
        separation_mode="original",
        quality="fast",
        pitch_semitones=0,
        tempo_ratio=1,
        preserve_formants=True,
        edits_json='{"version":1,"segments":[]}',
    )
    assert s.stem_volumes_json == "{}"


def test_mix_needs_inputs(tmp_path):
    with pytest.raises(ValueError):
        mix_files([], tmp_path / "x.wav")
