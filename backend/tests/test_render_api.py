"""Pitch/tempo + edits rendered through the API and real job subprocesses."""

import time

import pytest
import soundfile as sf

from tests.conftest import has_tool
from tests.test_library_api import make_wav, wait_jobs_finished
from tests.test_stretch import dominant_freq

pytestmark = pytest.mark.skipif(not has_tool("rubberband"), reason="rubberband not available")


def wait_render(client, song_id, target, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        state = client.get(f"/songs/{song_id}").json()[target]
        if state["status"] in ("ready", "failed"):
            return state
        time.sleep(0.1)
    raise AssertionError(f"{target} render stuck: {state}")


def test_pitch_tempo_and_edits_render(client, tmp_path):
    wav = make_wav(tmp_path / "tone.wav", seconds=4, sr=44100, freq=440)
    client.post("/songs/import", json={"paths": [str(wav)]})
    wait_jobs_finished(client)
    song = client.get("/songs").json()[0]

    # Vocal-removal modes need the separation first.
    r = client.post(f"/songs/{song['id']}/render", json={"target": "final"})
    assert r.status_code == 409 and r.json()["error_code"] == "separation_required"

    song = client.patch(
        f"/songs/{song['id']}",
        json={
            "separation_mode": "original",
            "pitch_semitones": 2,
            "tempo_ratio": 1.25,
            "edits": {"segments": [{"src_start": 0.5, "src_end": 2.5, "fade_out_s": 0.2}]},
        },
    ).json()
    assert song["output_duration_s"] == pytest.approx(1.6)
    assert song["stretched"]["status"] == "none" and song["final"]["status"] == "none"

    r = client.post(f"/songs/{song['id']}/render", json={"target": "final"})
    assert r.json()["status"] == "queued"
    assert wait_render(client, song["id"], "final")["status"] == "ready"
    song = client.get(f"/songs/{song['id']}").json()
    assert song["stretched"]["status"] == "ready"  # produced on the way

    final = tmp_path / "final.wav"
    final.write_bytes(client.get(f"/songs/{song['id']}/audio?stem=final").content)
    assert sf.info(final).duration == pytest.approx(1.6, abs=0.01)
    assert dominant_freq(final) == pytest.approx(440 * 2 ** (2 / 12), rel=0.01)
    assert client.get(f"/songs/{song['id']}/peaks?stem=final").status_code == 200

    # Changing only the edits reuses the stretched audio (no new Rubber Band run).
    song = client.patch(
        f"/songs/{song['id']}", json={"edits": {"segments": [{"src_start": 1, "src_end": 3}]}}
    ).json()
    assert song["stretched"]["status"] == "ready" and song["final"]["status"] == "none"

    # Preview: a short excerpt with the settings applied, without rendering the song.
    p = client.get(f"/songs/{song['id']}/preview?start_s=1&duration_s=3&pitch=-1&tempo=0.9")
    assert p.status_code == 200, p.text
    assert p.headers["content-type"] == "audio/wav"

    beats = client.get(f"/songs/{song['id']}/beats").json()
    assert beats["status"] == "ready"  # analyzed after import
