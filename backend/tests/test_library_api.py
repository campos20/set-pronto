"""End to end through the API and real `run-job` subprocesses (no AI models needed)."""

import time

import numpy as np
import soundfile as sf


def make_wav(path, seconds=3, sr=22050, freq=440):
    x = (0.4 * np.sin(2 * np.pi * freq * np.arange(seconds * sr) / sr)).astype(np.float32)
    sf.write(path, np.stack([x, x], 1), sr)
    return path


def wait_jobs_finished(client, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        jobs = client.get("/jobs").json()
        if jobs and all(j["status"] not in ("queued", "running") for j in jobs):
            return jobs
        time.sleep(0.1)
    raise AssertionError(f"jobs still active: {client.get('/jobs').json()}")


def test_import_play_and_separation_consent(client, tmp_path):
    wav = make_wav(tmp_path / "Minha Música.wav")
    r = client.post("/songs/import", json={"paths": [str(wav), str(tmp_path / "x.txt")]})
    assert r.status_code == 200
    body = r.json()
    assert len(body["job_ids"]) == 1
    assert body["rejected"] == [
        {"path": str(tmp_path / "x.txt"), "error_code": "unsupported_format"}
    ]

    jobs = wait_jobs_finished(client)
    assert jobs[0]["status"] == "done", jobs[0]
    songs = client.get("/songs").json()
    assert len(songs) == 1
    song = songs[0]
    assert song["title"] == "Minha Música"
    assert abs(song["duration_s"] - 3) < 0.01
    assert song["separation"]["status"] == "none"
    assert song["separation"]["model_installed"] is False

    # Same file again: no duplicate song.
    client.post("/songs/import", json={"paths": [str(wav)]})
    jobs = wait_jobs_finished(client)
    assert jobs[0]["result"] == {"song_id": song["id"], "duplicate": True}
    assert len(client.get("/songs").json()) == 1

    # Waveform and seekable audio.
    peaks = client.get(f"/songs/{song['id']}/peaks").json()
    assert peaks["peaks_per_second"] == 50 and len(peaks["data"]) == 300
    audio = client.get(f"/songs/{song['id']}/audio", headers={"Range": "bytes=0-99"})
    assert audio.status_code == 206 and len(audio.content) == 100
    assert client.get(f"/songs/{song['id']}/audio?stem=instrumental").json() == {
        "error_code": "stem_not_ready",
        "details": {},
    }

    # Vocal removal needs a model: the API asks for consent with the download size.
    r = client.post(f"/songs/{song['id']}/separate", json={})
    assert r.status_code == 409
    assert r.json()["error_code"] == "model_not_installed"
    assert r.json()["details"]["download_bytes"] > 50_000_000

    # Keeping the original needs no separation.
    r = client.patch(f"/songs/{song['id']}", json={"separation_mode": "original", "title": "Nova"})
    assert r.json()["separation"]["status"] == "not_needed" and r.json()["title"] == "Nova"

    assert client.delete(f"/songs/{song['id']}").status_code == 204
    assert client.get("/songs").json() == []


def test_models_listing(client):
    models = client.get("/models").json()
    assert {(m["mode"], m["tier"]) for m in models} == {
        ("instrumental", "fast"),
        ("instrumental", "best"),
        ("karaoke", "fast"),
        ("karaoke", "best"),
        ("stems", "fast"),
        ("stems", "best"),
    }
    assert all(not m["installed"] and m["size_on_disk"] == 0 for m in models)
    assert client.delete("/models/nope").json()["error_code"] == "model_unknown"
