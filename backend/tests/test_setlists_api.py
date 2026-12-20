"""Setlists end to end: items, prepare (normalize), audio, duplicate, export."""

import time

import numpy as np
import pytest
import soundfile as sf

from tests.conftest import has_tool
from tests.test_library_api import wait_jobs_finished


def tone(path, freq, amp, seconds=4, sr=44100):
    x = (amp * np.sin(2 * np.pi * freq * np.arange(seconds * sr) / sr)).astype(np.float32)
    sf.write(path, np.stack([x, x], 1), sr)
    return path


def import_songs(client, *paths):
    client.post("/songs/import", json={"paths": [str(p) for p in paths]})
    wait_jobs_finished(client)
    return {s["title"]: s for s in client.get("/songs").json()}


def wait_ready(client, sid, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        sl = client.get(f"/setlists/{sid}").json()
        if sl["item_count"] and not sl["preparing"]:
            return sl
        time.sleep(0.2)
    raise AssertionError(f"setlist still preparing: {sl}")


def test_setlist_lifecycle(client, tmp_path):
    songs = import_songs(
        client, tone(tmp_path / "Loud.wav", 440, 0.5), tone(tmp_path / "Quiet.wav", 330, 0.05)
    )
    for s in songs.values():  # no separation needed for this test
        client.patch(f"/songs/{s['id']}", json={"separation_mode": "original"})

    sl = client.post("/setlists", json={"name": "Show de sábado"}).json()
    assert sl["items"] == [] and sl["between_songs"] == "stop" and sl["target_lufs"] == -14
    sid = sl["id"]

    sl = client.put(
        f"/setlists/{sid}/items",
        json={
            "items": [
                {"song_id": songs["Quiet"]["id"]},
                {"song_id": songs["Loud"]["id"]},
            ]
        },
    ).json()
    assert [i["song"]["title"] for i in sl["items"]] == ["Quiet", "Loud"]
    assert {i["status"] for i in sl["items"]} == {"none"}
    assert sl["total_duration_s"] == pytest.approx(8, abs=0.01)

    # Reorder keeping item ids stable.
    ids = [i["id"] for i in sl["items"]]
    sl = client.put(
        f"/setlists/{sid}/items",
        json={
            "items": [
                {"id": ids[1], "song_id": songs["Loud"]["id"]},
                {"id": ids[0], "song_id": songs["Quiet"]["id"], "between_override": "auto"},
            ]
        },
    ).json()
    assert [i["id"] for i in sl["items"]] == [ids[1], ids[0]]
    assert sl["items"][1]["between_override"] == "auto"

    assert client.post(f"/setlists/{sid}/prepare", json={}).json() == {"queued": 2}
    sl = wait_ready(client, sid)
    assert sl["ready_count"] == 2 and sl["progress"] == pytest.approx(1)
    for item in sl["items"]:
        lo = item["loudness"]
        assert lo["lufs_after"] == pytest.approx(-14, abs=0.3)
        assert lo["tp_after"] <= -1.0
    by_title = {i["song"]["title"]: i for i in sl["items"]}
    assert by_title["Quiet"]["loudness"]["gain_db"] > by_title["Loud"]["loudness"]["gain_db"]

    audio = client.get(f"/setlists/{sid}/items/{ids[0]}/audio")
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/wav"
    assert client.post(f"/setlists/{sid}/prepare", json={}).json() == {"queued": 0}  # cached

    copy = client.post(f"/setlists/{sid}/duplicate", json={"name": "Cópia"}).json()
    assert copy["id"] != sid and copy["ready_count"] == 2  # same target: shares the renders

    summaries = client.get("/setlists").json()
    assert {s["name"] for s in summaries} == {"Show de sábado", "Cópia"}
    assert songs["Loud"]["id"] in {i["song"]["id"] for i in sl["items"]}
    song = client.get(f"/songs/{songs['Loud']['id']}").json()
    assert song["setlist_count"] == 2

    # A different loudness target means new renders.
    sl = client.patch(f"/setlists/{copy['id']}", json={"target_lufs": -16}).json()
    assert sl["ready_count"] == 0

    if has_tool("ffmpeg"):
        out = tmp_path / "export"
        out.mkdir()
        for fmt, ext in (("wav24", "wav"), ("mp3", "mp3")):
            job = client.post(
                f"/setlists/{sid}/export", json={"dest_dir": str(out), "format": fmt}
            ).json()
            assert job["job_id"]
            jobs = wait_jobs_finished(client)
            done = next(j for j in jobs if j["id"] == job["job_id"])
            assert done["status"] == "done", done
            folder = done["result"]["folder"]
            assert done["result"]["files"] == [f"01 - Loud.{ext}", f"02 - Quiet.{ext}"]
            assert "Show de sábado" in folder
        info = sf.info(str(next((out / "Show de sábado").glob("01*.wav"))))
        assert info.subtype == "PCM_24" and info.samplerate == 44100

        # Only some songs: they keep their number in the show.
        url = f"/setlists/{sid}/export"
        body = {"dest_dir": str(out), "item_ids": [ids[0]]}
        job = client.post(url, json=body).json()
        done = next(j for j in wait_jobs_finished(client) if j["id"] == job["job_id"])
        assert done["status"] == "done", done
        assert done["result"]["files"] == ["02 - Quiet.wav"]
        r = client.post(url, json={**body, "item_ids": ["nope"]})
        assert r.status_code == 404 and r.json()["error_code"] == "setlist_item_not_found"
        assert client.post(url, json={**body, "item_ids": []}).status_code == 422

    # Deleting a song removes it from setlists.
    client.delete(f"/songs/{songs['Quiet']['id']}")
    assert [i["song"]["title"] for i in client.get(f"/setlists/{sid}").json()["items"]] == ["Loud"]
    assert client.delete(f"/setlists/{copy['id']}").status_code == 204


def test_prepare_asks_before_downloading_models(client, tmp_path):
    songs = import_songs(client, tone(tmp_path / "Song.wav", 440, 0.3))
    sid = client.post("/setlists", json={"name": "Set"}).json()["id"]
    client.put(
        f"/setlists/{sid}/items", json={"items": [{"song_id": s["id"]} for s in songs.values()]}
    )
    r = client.post(f"/setlists/{sid}/prepare", json={})
    assert r.status_code == 409 and r.json()["error_code"] == "model_not_installed"
    assert r.json()["details"]["download_bytes"] > 50_000_000


def test_export_requires_a_prepared_setlist(client, tmp_path):
    songs = import_songs(client, tone(tmp_path / "A.wav", 440, 0.3))
    sid = client.post("/setlists", json={"name": "Set"}).json()["id"]
    client.put(
        f"/setlists/{sid}/items", json={"items": [{"song_id": s["id"]} for s in songs.values()]}
    )
    r = client.post(f"/setlists/{sid}/export", json={"dest_dir": str(tmp_path)})
    assert r.status_code == 409 and r.json()["error_code"] == "setlist_not_ready"
