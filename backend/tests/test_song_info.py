"""Song information: key and tuning found by listening, plus facts about the file."""

import json

import numpy as np
import pytest
import soundfile as sf

from set_pronto.audio import key as keys
from set_pronto.audio.key import Key
from tests.test_library_api import wait_jobs_finished

SR = 22050
MAJOR, MINOR = (0, 4, 7), (0, 3, 7)


def song(chords, cents=0.0, repeats=4):
    """(semitones above C, triad) chords of one second each, with a bass note."""
    t = np.arange(SR) / SR
    out = []
    for root, triad in chords * repeats:
        notes = [48 + root % 12, *(60 + (root + i) % 12 for i in triad)]
        freqs = [440 * 2 ** ((n - 69 + cents / 100) / 12) for n in notes]
        out.append(sum(np.sin(2 * np.pi * h * f * t) / h for f in freqs for h in (1, 2, 3)))
    return (0.05 * np.concatenate(out)).astype(np.float32)


@pytest.mark.parametrize(
    ("chords", "cents", "expected"),
    [
        ([(7, MAJOR), (0, MAJOR), (2, MAJOR), (7, MAJOR)], 0, Key(7, "major")),  # G C D G
        ([(2, MAJOR), (9, MAJOR), (11, MINOR), (7, MAJOR)], 30, Key(2, "major")),  # D A Bm G
        ([(9, MINOR), (2, MINOR), (4, MAJOR), (9, MINOR)], -35, Key(9, "minor")),  # Am Dm E Am
    ],
)
def test_key_and_tuning(chords, cents, expected):
    key, tuning = keys.analyze(song(chords, cents), SR)
    assert key == expected
    assert tuning == pytest.approx(cents, abs=4)


def test_silence_and_noise_have_no_key():
    assert keys.analyze(np.zeros(SR * 3, dtype=np.float32), SR) == (None, None)
    assert keys.key_of(np.full(12, 0.5)) is None
    for seed in range(4):
        noise = 0.1 * np.random.default_rng(seed).standard_normal(SR * 8).astype(np.float32)
        assert keys.analyze(noise, SR)[0] is None


def test_info_of_a_song(client, paths, tmp_path):
    chords = [(7, MAJOR), (0, MAJOR), (2, MAJOR), (7, MAJOR)]
    sf.write(tmp_path / "G.wav", song(chords), SR)
    client.post("/songs/import", json={"paths": [str(tmp_path / "G.wav")]})
    wait_jobs_finished(client)
    sid = client.get("/songs").json()[0]["id"]
    info = client.get(f"/songs/{sid}/info").json()
    assert info["status"] == "ready" and info["key"] == {"tonic": 7, "mode": "major"}
    assert (info["format"], info["sample_rate"], info["channels"]) == ("WAV", SR, 1)
    assert info["origin_url"] is None and info["setlists"] == []

    setlist = client.post("/setlists", json={"name": "Friday"}).json()
    items = {"items": [{"song_id": sid}, {"song_id": sid}]}
    client.put(f"/setlists/{setlist['id']}/items", json=items)
    assert client.get(f"/songs/{sid}/info").json()["setlists"] == ["Friday"]

    # A song analyzed by an older version (beats only): found when first asked for.
    key_file = next((paths.library / "peaks").glob("key-*.json"))
    key_file.unlink()
    assert client.get(f"/songs/{sid}/info").json()["status"] == "pending"
    wait_jobs_finished(client)
    assert client.get(f"/songs/{sid}/info").json()["key"] == info["key"]

    # With the lead sheet's chords, the key is the one the lead sheet shows.
    services = client.app.state.services
    sha = key_file.name.split("-")[1]
    from set_pronto.jobs.handlers.leadsheet import analysis_file

    beats = [i * 0.5 for i in range(32)]
    segments = [[i * 2, i * 2 + 2, c] for i, c in enumerate(["E:min", "A:min", "B:min", "E:min"])]
    analysis_file(paths, sha, services.registry.chord_model()).write_text(
        json.dumps({"beats": beats, "segments": segments})
    )
    assert client.get(f"/songs/{sid}/info").json()["key"] == {"tonic": 4, "mode": "minor"}


def test_failed_analysis_is_not_retried_forever(client, paths, tmp_path):
    sf.write(tmp_path / "a.wav", song([(0, MAJOR)]), SR)
    client.post("/songs/import", json={"paths": [str(tmp_path / "a.wav")]})
    wait_jobs_finished(client)
    sid = client.get("/songs").json()[0]["id"]
    next((paths.library / "peaks").glob("key-*.json")).unlink()
    client.app.state.services.db.conn().execute(
        "UPDATE jobs SET status = 'failed' WHERE type = 'analyze'"
    )
    assert client.get(f"/songs/{sid}/info").json()["status"] == "failed"
    jobs = [j for j in client.get("/jobs").json() if j["type"] == "analyze"]
    assert len(jobs) == 1


def test_key_corrected_by_hand(client, paths, tmp_path):
    sf.write(tmp_path / "a.wav", song([(0, MAJOR), (5, MAJOR), (7, MAJOR), (0, MAJOR)]), SR)
    client.post("/songs/import", json={"paths": [str(tmp_path / "a.wav")]})
    wait_jobs_finished(client)
    sid = client.get("/songs").json()[0]["id"]
    c, a_minor = {"tonic": 0, "mode": "major"}, {"tonic": 9, "mode": "minor"}

    def keys_now():
        info = client.get(f"/songs/{sid}/info").json()
        return info["key"], info["key_corrected"], info["detected_key"]

    assert keys_now() == (c, False, c)
    assert client.patch(f"/songs/{sid}", json={"key": a_minor}).status_code == 200
    assert keys_now() == (a_minor, True, c)
    client.patch(f"/songs/{sid}", json={"pitch_semitones": 2})  # other changes leave it alone
    assert keys_now() == (a_minor, True, c)
    bad = {"key": {"tonic": 12, "mode": "major"}}
    assert client.patch(f"/songs/{sid}", json=bad).status_code == 422
    client.patch(f"/songs/{sid}", json={"key": None})
    assert keys_now() == (c, False, c)

    # It works even if the analysis found nothing.
    next((paths.library / "peaks").glob("key-*.json")).write_text(
        json.dumps({"key": None, "tuning_cents": None})
    )
    assert keys_now() == (None, False, None)
    client.patch(f"/songs/{sid}", json={"key": c})
    assert keys_now() == (c, True, None)
