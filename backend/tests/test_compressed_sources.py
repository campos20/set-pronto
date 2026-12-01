"""M4A/AAC originals (e.g. YouTube imports) must reach the separation engine in a readable format.

Regression: librosa >= 1.0 reads only through libsndfile, which cannot open M4A, so separating an
M4A crashed with "Format not recognised".
"""

import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from set_pronto.core import db
from set_pronto.core.binaries import find_tool
from set_pronto.jobs.handlers import separate
from set_pronto.library import audio
from set_pronto.library import repo as library_repo
from set_pronto.library.audio import AudioInfo
from tests.conftest import has_tool

pytestmark = pytest.mark.skipif(not has_tool("ffmpeg"), reason="ffmpeg needed to make an M4A")


def make_m4a(tmp_path: Path) -> Path:
    wav = tmp_path / "src.wav"
    t = np.arange(44100 * 2) / 44100
    x = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    sf.write(wav, np.stack([x, x], 1), 44100)
    m4a = tmp_path / "song.m4a"
    subprocess.run(
        [find_tool("ffmpeg"), "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", str(m4a)],
        check=True,
    )
    return m4a


def test_m4a_is_decoded_wav_passes_through(tmp_path):
    m4a = make_m4a(tmp_path)
    assert not audio.readable_by_libsndfile(m4a)
    decoded = audio.libsndfile_input(m4a, tmp_path / "decoded" / "x.wav")
    assert decoded != m4a and audio.readable_by_libsndfile(decoded)
    assert sf.info(str(decoded)).duration == pytest.approx(2.0, abs=0.1)
    wav = tmp_path / "src.wav"
    assert audio.libsndfile_input(wav, tmp_path / "unused.wav") == wav


def test_separation_job_hands_the_engine_a_readable_file(tmp_path, paths, monkeypatch):
    paths.ensure()
    database = db.Database(paths.database)
    db.migrate(database.conn())
    m4a = make_m4a(tmp_path)
    sha = "a" * 64
    dest = paths.source_file(sha, ".m4a")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(m4a.read_bytes())
    library_repo.upsert_source(
        database.conn(), sha, ".m4a", "song.m4a", "youtube", AudioInfo(2.0, 44100, 2)
    )

    seen = []

    class FakeAdapter:
        def __init__(self, *a, **k):
            pass

        def separate(self, audio_path, out_dir, progress):
            seen.append(audio_path)
            assert audio.readable_by_libsndfile(audio_path), audio_path
            out_dir.mkdir(parents=True, exist_ok=True)
            data, sr = sf.read(str(audio_path), always_2d=True)
            stems = {}
            for name in ("instrumental", "vocals"):
                stems[name] = out_dir / f"{name}.wav"
                sf.write(stems[name], data, sr)
            return stems

    monkeypatch.setattr(separate, "AudioSeparatorAdapter", FakeAdapter)
    monkeypatch.setattr(
        separate.ModelStore,
        "status",
        lambda self, m: SimpleNamespace(installed=True, size_on_disk=0),
    )
    model = separate.load_registry().models[0]
    ctx = SimpleNamespace(
        payload={"model_id": model.id, "source_sha256": sha},
        paths=paths,
        conn=database.conn(),
        progress=lambda f: None,
    )
    result = separate.run(ctx)
    assert set(result["stems"]) == {"instrumental", "vocals"}
    assert seen[0].suffix == ".wav" and seen[0].parent.name == "decoded"
    # Second separation of the same source (another model) reuses the decode.
    other = separate.load_registry().models[1]
    separate.run(
        SimpleNamespace(**{**ctx.__dict__, "payload": {"model_id": other.id, "source_sha256": sha}})
    )
    assert seen[1] == seen[0]
    database.close()
