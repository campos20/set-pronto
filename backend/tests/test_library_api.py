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
        ("chords", "fast"),
        ("notes", "fast"),
    }
    assert all(not m["installed"] and m["size_on_disk"] == 0 for m in models)
    assert client.delete("/models/nope").json()["error_code"] == "model_unknown"


def test_leadsheet(client, paths, tmp_path):
    """Consent, then a real job writing MusicXML from a cached analysis (no model run)."""
    import json
    import xml.etree.ElementTree as ET

    from set_pronto.core.hashing import sha256_file
    from set_pronto.jobs.handlers.leadsheet import analysis_file
    from set_pronto.separation.registry import load_registry

    wav = make_wav(tmp_path / "Song.wav", seconds=8)
    client.post("/songs/import", json={"paths": [str(wav)]})
    wait_jobs_finished(client)
    song = client.get("/songs").json()[0]
    assert song["leadsheet"] == {
        "status": "none", "job_id": None, "progress": None, "eta_s": None, "error_code": None,
        "waiting_for_model": False, "path": None, "bars": None, "key": None,
    }  # fmt: skip
    dest = tmp_path / "out" / "Song.musicxml"
    url = f"/songs/{song['id']}/leadsheet"

    # Wrong destinations are refused before anything runs.
    bad = client.post(url, json={"dest_path": str(tmp_path / "Song.pdf")})
    assert bad.status_code == 400 and bad.json()["error_code"] == "leadsheet_destination_invalid"
    bad = client.post(url, json={"dest_path": str(dest)})  # folder does not exist
    assert bad.json()["error_code"] == "leadsheet_destination_missing"
    dest.parent.mkdir()

    # The chord model is a small download: the API asks first.
    r = client.post(url, json={"dest_path": str(dest)})
    assert r.status_code == 409 and r.json()["error_code"] == "model_not_installed"
    assert 20_000_000 < r.json()["details"]["download_bytes"] < 40_000_000

    # Pretend the model is installed and the analysis was cached by an earlier run.
    model = load_registry().chord_model()
    paths.models.mkdir(parents=True, exist_ok=True)
    for f in model.files:
        with open(paths.models / f.name, "wb") as fh:
            fh.truncate(f.size)
    sha = sha256_file(wav)
    cached = analysis_file(paths, sha, model)
    cached.parent.mkdir(parents=True, exist_ok=True)
    chords = ["D:maj", "B:min", "G:maj", "A:7"]
    cached.write_text(json.dumps({
        "beats": [i * 0.5 for i in range(16)],
        "segments": [[i * 2.0, i * 2.0 + 2, c] for i, c in enumerate(chords)],
    }))  # fmt: skip
    client.patch(f"/songs/{song['id']}", json={"pitch_semitones": 2})

    r = client.post(url, json={"dest_path": str(dest)})
    assert r.status_code == 200 and r.json()["status"] == "queued"
    jobs = wait_jobs_finished(client)
    assert jobs[0]["type"] == "leadsheet" and jobs[0]["status"] == "done", jobs[0]
    state = client.get(f"/songs/{song['id']}").json()["leadsheet"]
    assert state["status"] == "done" and state["path"] == str(dest)
    assert (state["bars"], state["key"]) == (4, "E")  # D major, two semitones up

    root = ET.fromstring(dest.read_text("utf-8").split("\n", 2)[2])
    assert root.findtext("work/work-title") == "Song"
    steps = [h.findtext("root/root-step") + (h.findtext("root/root-alter") or "")
             for h in root.iter("harmony")]  # fmt: skip
    assert steps == ["E", "C1", "A", "B"]  # E, C#m, A, B7


def test_leadsheet_solos(client, paths, tmp_path):
    """Marked bars: the grid, consent for both models, and notes in the sheet from cached runs."""
    import json
    import xml.etree.ElementTree as ET

    from set_pronto.core.hashing import sha256_file
    from set_pronto.jobs.handlers.leadsheet import analysis_file, notes_file
    from set_pronto.separation.registry import load_registry

    wav = make_wav(tmp_path / "Solo.wav", seconds=8)
    client.post("/songs/import", json={"paths": [str(wav)]})
    wait_jobs_finished(client)
    song = client.get("/songs").json()[0]
    sid = song["id"]
    assert song["solos"] == {"version": 1, "source": "auto", "regions": []}
    assert song["solo_sources"] == ["mix"]  # not separated yet
    assert client.get(f"/songs/{sid}/leadsheet/bars").json() == {"status": "none", "bars": []}

    # Regions are stored sorted and merged (two marked bars side by side make one solo).
    regions = [{"src_start": 4.0, "src_end": 6.0}, {"src_start": 2.0, "src_end": 4.0}]
    song = client.patch(f"/songs/{sid}", json={"solos": {"regions": regions}}).json()
    assert song["solos"]["regions"] == [{"src_start": 2.0, "src_end": 6.0}]
    bad = client.patch(
        f"/songs/{sid}", json={"solos": {"regions": [{"src_start": 3, "src_end": 1}]}}
    )
    assert bad.status_code == 422

    dest = tmp_path / "Solo.musicxml"
    url = f"/songs/{sid}/leadsheet"
    chord_model, notes_model = load_registry().chord_model(), load_registry().notes_model()
    r = client.post(url, json={"dest_path": str(dest)})
    assert r.status_code == 409 and r.json()["error_code"] == "model_not_installed"
    both = sum(f.size for m in (chord_model, notes_model) for f in m.files)
    assert r.json()["details"]["download_bytes"] == both

    # A stem that this song does not have cannot be transcribed.
    client.patch(f"/songs/{sid}", json={"solos": {"source": "bass", "regions": regions}})
    r = client.post(url, json={"dest_path": str(dest), "allow_download": True})
    assert r.status_code == 409 and r.json()["error_code"] == "leadsheet_stem_missing"
    client.patch(f"/songs/{sid}", json={"solos": {"source": "auto", "regions": regions}})

    # Both models "installed", the chord analysis and the solo's notes cached by earlier runs.
    paths.models.mkdir(parents=True, exist_ok=True)
    for f in [*chord_model.files, *notes_model.files]:
        with open(paths.models / f.name, "wb") as fh:
            fh.truncate(f.size)
    sha = sha256_file(wav)
    cached = analysis_file(paths, sha, chord_model)
    cached.parent.mkdir(parents=True, exist_ok=True)
    chords = ["D:maj", "B:min", "G:maj", "A:7"]
    cached.write_text(json.dumps({
        "beats": [i * 0.5 for i in range(16)],
        "segments": [[i * 2.0, i * 2.0 + 2, c] for i, c in enumerate(chords)],
    }))  # fmt: skip
    melody = [(2.0 + i * 0.5, 2.45 + i * 0.5, p, 0.8) for i, p in enumerate([74, 76, 78, 79])]
    notes_file(paths, sha, sha, notes_model, 2.0, 6.0).write_text(json.dumps(melody))

    bars = client.get(f"/songs/{sid}/leadsheet/bars").json()
    assert bars["status"] == "ready"
    assert [b["chords"] for b in bars["bars"]] == [["D"], ["Bm"], ["G"], ["A7"]]
    assert [(b["start_s"], b["end_s"]) for b in bars["bars"]][:2] == [(0.0, 2.0), (2.0, 4.0)]

    r = client.post(url, json={"dest_path": str(dest)})
    assert r.status_code == 200, r.json()
    jobs = wait_jobs_finished(client)
    assert jobs[0]["type"] == "leadsheet" and jobs[0]["status"] == "done", jobs[0]

    root = ET.fromstring(dest.read_text("utf-8").split("\n", 2)[2])
    measures = root.findall("part/measure")
    pitched = [
        [n.findtext("pitch/step") + n.findtext("pitch/octave") for n in m.iter("note")
         if n.find("pitch") is not None]
        for m in measures
    ]  # fmt: skip
    assert pitched[0] == [] and pitched[2] == [] and pitched[3] == []
    assert pitched[1] == ["D5", "E5", "F5", "G5"]  # F# spelled as F + alter
