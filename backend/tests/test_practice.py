"""Practice mode: the original at its own key and speed, without preparing the song for a show."""

import sqlite3
import time

import pytest
import soundfile as sf

from set_pronto.library import service
from tests.conftest import has_tool
from tests.test_library_api import make_wav, wait_jobs_finished
from tests.test_stretch import dominant_freq

needs_rubberband = pytest.mark.skipif(not has_tool("rubberband"), reason="rubberband not available")


def import_song(client, tmp_path, seconds=4):
    wav = make_wav(tmp_path / "tone.wav", seconds=seconds, sr=44100, freq=440)
    client.post("/songs/import", json={"paths": [str(wav)]})
    wait_jobs_finished(client)
    return client.get("/songs").json()[0]


def set_practice(client, sid, **practice):
    r = client.patch(f"/songs/{sid}", json={"practice": practice})
    assert r.status_code == 200, r.text
    return r.json()


def render_practice(client, sid, timeout=60):
    client.post(f"/songs/{sid}/render", json={"target": "practice"})
    deadline = time.time() + timeout
    while time.time() < deadline:
        state = client.get(f"/songs/{sid}").json()["practice"]["audio"]
        if state["status"] in ("ready", "failed"):
            return state
        time.sleep(0.1)
    raise AssertionError(f"practice render stuck: {state}")


def test_settings_are_saved_apart_from_the_show(client, tmp_path):
    song = import_song(client, tmp_path)
    sid = song["id"]
    # A new song plays right away at its original key and speed, with no vocal removal.
    assert song["separation"]["status"] == "none"
    assert song["practice"]["audio"]["status"] == "ready"
    assert song["practice"]["loop"] is None
    assert client.get(f"/songs/{sid}/audio?stem=practice").status_code == 200

    loop = {"start_s": 1, "end_s": 2.5}
    after = set_practice(client, sid, pitch_semitones=-2, tempo_ratio=0.75, loop=loop)
    assert after["practice"] | {"audio": None} == {
        "pitch_semitones": -2,
        "tempo_ratio": 0.75,
        "loop": loop,
        "audio": None,
    }
    assert after["practice"]["audio"]["status"] == "none"
    for field in ("pitch_semitones", "tempo_ratio", "separation_mode", "stretched", "final"):
        assert after[field] == song[field]
    assert client.get(f"/songs/{sid}/audio?stem=practice").status_code == 404
    # The whole practice object is replaced: leaving the loop out removes it.
    assert set_practice(client, sid, tempo_ratio=0.75)["practice"]["loop"] is None

    for bad in ({"loop": {"start_s": 2, "end_s": 1}}, {"tempo_ratio": 0.2}):
        assert client.patch(f"/songs/{sid}", json={"practice": bad}).status_code == 422


@needs_rubberband
def test_render_excerpt_and_cleanup(client, paths, tmp_path):
    sid = import_song(client, tmp_path)["id"]
    set_practice(client, sid, pitch_semitones=2, tempo_ratio=0.5)
    assert render_practice(client, sid)["status"] == "ready"
    out = tmp_path / "practice.wav"
    out.write_bytes(client.get(f"/songs/{sid}/audio?stem=practice").content)
    assert sf.info(out).duration == pytest.approx(8, abs=0.02)
    assert dominant_freq(out) == pytest.approx(440 * 2 ** (2 / 12), rel=0.01)

    # The part on repeat, from the original even though the vocals were never removed.
    url = f"/songs/{sid}/preview?start_s=0.5&duration_s=3&pitch=2&tempo=0.5"
    assert client.get(url).json()["error_code"] == "separation_required"
    r = client.get(f"{url}&original=true")
    assert r.status_code == 200, r.text
    out.write_bytes(r.content)
    assert sf.info(out).duration == pytest.approx(6, abs=0.02)

    client.post("/system/cleanup")
    assert client.get(f"/songs/{sid}/audio?stem=practice").status_code == 200
    set_practice(client, sid)
    client.post("/system/cleanup")  # not used any more
    assert not list((paths.library / "renders" / "stretched").glob("*.wav"))


@needs_rubberband
def test_only_recent_speeds_are_kept(client, paths, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "PRACTICE_RENDERS_KEPT", 2)
    sid = import_song(client, tmp_path)["id"]
    # The show uses the first one too (same original audio, key and speed): never removed.
    client.patch(f"/songs/{sid}", json={"separation_mode": "original", "tempo_ratio": 0.9})
    for tempo in (0.9, 0.8, 0.7, 0.6):
        set_practice(client, sid, tempo_ratio=tempo)
        assert render_practice(client, sid)["status"] == "ready"
    assert len(list((paths.library / "renders" / "stretched").glob("*.wav"))) == 3
    assert client.get(f"/songs/{sid}").json()["stretched"]["status"] == "ready"
    set_practice(client, sid, tempo_ratio=0.7)  # the previous speed is still there
    assert client.get(f"/songs/{sid}").json()["practice"]["audio"]["status"] == "ready"


@needs_rubberband
def test_speeds_finished_while_being_replaced_are_removed_too(client, paths, tmp_path, monkeypatch):
    """The file is ready a moment before its job ends: a new speed asked right then marks the job
    as cancelled, but its audio is complete and must still count as one of the recent speeds."""
    monkeypatch.setattr(service, "PRACTICE_RENDERS_KEPT", 2)
    sid = import_song(client, tmp_path)["id"]
    for tempo in (0.9, 0.8, 0.7):
        set_practice(client, sid, tempo_ratio=tempo)
        assert render_practice(client, sid)["status"] == "ready"
        wait_jobs_finished(client)
        with sqlite3.connect(paths.database) as db:
            db.execute("UPDATE jobs SET status = 'cancelled' WHERE type = 'render'")
    assert len(list((paths.library / "renders" / "stretched").glob("*.wav"))) == 2


@needs_rubberband
def test_new_speed_replaces_one_still_rendering(client, tmp_path):
    sid = import_song(client, tmp_path, seconds=40)["id"]
    set_practice(client, sid, tempo_ratio=0.5)
    first = client.post(f"/songs/{sid}/render", json={"target": "practice"}).json()["job_id"]
    set_practice(client, sid, tempo_ratio=0.9)
    assert render_practice(client, sid)["status"] == "ready"
    jobs = {j["id"]: j["status"] for j in client.get("/jobs").json()}
    assert jobs[first] == "cancelled"


@pytest.mark.skipif(not has_tool("ffmpeg"), reason="ffmpeg not available")
def test_aiff_is_served_as_wav(client, tmp_path):
    data, sr = sf.read(make_wav(tmp_path / "tone.wav", seconds=2, sr=44100, freq=440))
    sf.write(tmp_path / "tone.aiff", data, sr)
    client.post("/songs/import", json={"paths": [str(tmp_path / "tone.aiff")]})
    wait_jobs_finished(client)
    sid = client.get("/songs").json()[0]["id"]
    r = client.get(f"/songs/{sid}/audio?stem=practice")
    assert r.headers["content-type"] == "audio/wav" and r.content[:4] == b"RIFF"
