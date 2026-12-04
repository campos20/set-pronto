"""Stems mode end to end: separation output (faked: no models in tests), per-stem volumes, the
editor's mix, normalized stems that sum to the normalized mix, stems export, cleanup."""

import io

import numpy as np
import pytest
import soundfile as sf

from set_pronto.jobs.stems import stems_key
from set_pronto.library import audio
from set_pronto.library import repo as library_repo
from tests.conftest import has_tool
from tests.test_library_api import wait_jobs_finished
from tests.test_render_api import wait_render
from tests.test_setlists_api import wait_ready

SR = 44100
SECONDS = 4
STEMS = {"vocals": 440, "drums": 110, "bass": 55, "other": 880}


def tone(freq, amp=0.1):
    x = (amp * np.sin(2 * np.pi * freq * np.arange(SECONDS * SR) / SR)).astype(np.float32)
    return np.stack([x, x], 1)


def import_stems_song(client, tmp_path):
    src = tmp_path / "Song.wav"
    sf.write(src, sum(tone(f) for f in STEMS.values()), SR)
    client.post("/songs/import", json={"paths": [str(src)]})
    wait_jobs_finished(client)
    song = client.get("/songs").json()[0]
    return client.patch(f"/songs/{song['id']}", json={"separation_mode": "stems"}).json()


def fake_separation(client, song_id):
    """What the separate job leaves behind, without running a model."""
    services = client.app.state.services
    conn = services.db.conn()
    song = library_repo.get_song(conn, song_id)
    model = services.registry.model_for("stems", song["quality"])
    key = stems_key(song["source_sha256"], model)
    folder = services.paths.stems_dir(key)
    folder.mkdir(parents=True)
    stems = {}
    for name, freq in STEMS.items():
        path = folder / f"{name}.wav"
        sf.write(path, tone(freq), SR, subtype="FLOAT")
        audio.write_peaks(path, services.paths.peaks_file(f"stem-{key}-{name}"))
        stems[name] = str(path.relative_to(services.paths.library))
    library_repo.save_separation(conn, song["source_sha256"], model.id, model.revision, stems)


def read(client, url):
    r = client.get(url)
    assert r.status_code == 200, r.text
    data, sr = sf.read(io.BytesIO(r.content), dtype="float32", always_2d=True)
    return data


def dominant(data, freq):
    """Amplitude of `freq` in the first channel."""
    x = data[:, 0].astype(np.float64)
    spectrum = np.abs(np.fft.rfft(x)) / (len(x) / 2)
    return spectrum[round(freq * len(x) / SR)]


def test_stems_song_mix_setlist_and_export(client, paths, tmp_path):
    song = import_stems_song(client, tmp_path)
    sid = song["id"]
    assert song["separation"]["status"] == "none"
    assert song["separation"]["model_id"] == "htdemucs"
    assert song["stem_volumes"] == {"vocals": 1, "drums": 1, "bass": 1, "other": 1}
    assert song["stretched"]["status"] == "blocked"

    fake_separation(client, sid)
    song = client.get(f"/songs/{sid}").json()
    assert song["separation"]["status"] == "ready"
    assert song["separation"]["stems"] == ["bass", "drums", "other", "vocals"]
    # Raw stems play and have waveforms in the song screen.
    assert client.get(f"/songs/{sid}/audio?stem=drums").status_code == 200
    assert client.get(f"/songs/{sid}/peaks?stem=bass").status_code == 200
    # Without key/tempo changes only the mix of the stems is missing: quick, the UI just starts it.
    assert song["stretched"] == {**song["stretched"], "status": "none", "quick": True}

    # Mute the drums, half the bass: the editor's audio is the mix at those volumes.
    song = client.patch(f"/songs/{sid}", json={"stem_volumes": {"drums": 0, "bass": 0.5}}).json()
    assert song["stem_volumes"] == {"vocals": 1, "drums": 0, "bass": 0.5, "other": 1}
    r = client.patch(f"/songs/{sid}", json={"stem_volumes": {"drums": 3}})
    assert r.status_code == 422
    assert client.post(f"/songs/{sid}/render", json={"target": "stretched"}).json()["job_id"]
    assert wait_render(client, sid, "stretched")["status"] == "ready"
    mix = read(client, f"/songs/{sid}/audio?stem=edit_base")
    assert dominant(mix, 110) < 0.001  # drums muted
    assert dominant(mix, 55) == pytest.approx(0.05, abs=0.005)
    assert dominant(mix, 440) == pytest.approx(0.1, abs=0.005)

    # Previews mix the stems too.
    p = client.get(f"/songs/{sid}/preview?start_s=0&duration_s=3")
    assert p.status_code == 200, p.text
    assert dominant(sf.read(io.BytesIO(p.content), always_2d=True)[0], 110) < 0.001

    setlist = client.post("/setlists", json={"name": "Show"}).json()
    client.put(f"/setlists/{setlist['id']}/items", json={"items": [{"song_id": sid}]})
    client.post(f"/setlists/{setlist['id']}/prepare", json={})
    sl = wait_ready(client, setlist["id"])
    item = sl["items"][0]
    assert item["status"] == "ready", item
    assert item["loudness"]["lufs_after"] == pytest.approx(-14, abs=0.3)
    assert item["stems"] == [
        {"name": "vocals", "volume": 1},
        {"name": "drums", "volume": 0},
        {"name": "bass", "volume": 0.5},
        {"name": "other", "volume": 1},
    ]

    base = f"/setlists/{setlist['id']}/items/{item['id']}/audio"
    normalized_mix = read(client, base)
    stems = {s["name"]: read(client, f"{base}?stem={s['name']}") for s in item["stems"]}
    # Normalized stems keep their full level (the show mixer applies the volumes) and sum,
    # at the song's volumes, to the normalized mix.
    assert dominant(stems["drums"], 110) > 0.05
    summed = sum(s["volume"] * stems[s["name"]] for s in item["stems"])
    assert np.max(np.abs(summed - normalized_mix)) < 1e-4
    assert client.get(f"{base}?stem=instrumental").json()["error_code"] == "stem_not_ready"

    if has_tool("ffmpeg"):
        out = tmp_path / "export"
        out.mkdir()
        job = client.post(
            f"/setlists/{setlist['id']}/export",
            json={"dest_dir": str(out), "stems": True, "stem_labels": {"bass": "Baixo"}},
        ).json()
        done = next(j for j in wait_jobs_finished(client) if j["id"] == job["job_id"])
        assert done["status"] == "done", done
        assert done["result"]["files"] == [
            "01 - Song.wav",
            "01 - Song/01 - Song - Vocals.wav",
            "01 - Song/01 - Song - Baixo.wav",  # drums are muted: left out
            "01 - Song/01 - Song - Other.wav",
        ]
        bass, _ = sf.read(out / "Show" / "01 - Song" / "01 - Song - Baixo.wav", always_2d=True)
        assert dominant(bass, 55) == pytest.approx(0.5 * dominant(stems["bass"], 55), rel=0.01)

    # Free up space keeps everything the song and the setlist use.
    client.post("/system/cleanup")
    assert client.get(base).status_code == 200
    assert client.get(f"{base}?stem=drums").status_code == 200
    assert client.get(f"/songs/{sid}/audio?stem=edit_base").status_code == 200

    # A new volume re-normalizes; the setlist needs preparing again.
    client.patch(f"/songs/{sid}", json={"stem_volumes": {"drums": 1}})
    assert client.get(f"/setlists/{setlist['id']}").json()["ready_count"] == 0


@pytest.mark.skipif(not has_tool("rubberband"), reason="rubberband not available")
def test_stems_pitch_is_applied_to_every_stem_once(client, paths, tmp_path):
    song = import_stems_song(client, tmp_path)
    sid = song["id"]
    fake_separation(client, sid)
    song = client.patch(f"/songs/{sid}", json={"pitch_semitones": 2}).json()
    assert song["stretched"]["status"] == "none" and song["stretched"]["quick"] is False

    client.post(f"/songs/{sid}/render", json={"target": "stretched"})
    assert wait_render(client, sid, "stretched")["status"] == "ready"
    stretched = list((paths.library / "renders" / "stretched").glob("*.wav"))
    assert len(stretched) == 4  # one per stem

    # A volume change only needs a new mix of the stretched stems.
    song = client.patch(f"/songs/{sid}", json={"stem_volumes": {"vocals": 0}}).json()
    assert song["stretched"]["status"] == "none" and song["stretched"]["quick"] is True
    client.post(f"/songs/{sid}/render", json={"target": "stretched"})
    assert wait_render(client, sid, "stretched")["status"] == "ready"
    assert len(list((paths.library / "renders" / "stretched").glob("*.wav"))) == 4
    mix = read(client, f"/songs/{sid}/audio?stem=edit_base")
    shifted = 440 * 2 ** (2 / 12)
    assert dominant(mix, shifted) < 0.01  # vocals muted
