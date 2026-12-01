import pytest

from tests.test_library_api import make_wav, wait_jobs_finished


def test_cleanup_removes_only_unused_files(client, paths, tmp_path):
    keep_wav = make_wav(tmp_path / "Keep.wav", freq=440)
    gone_wav = make_wav(tmp_path / "Gone.wav", freq=550)
    client.post("/songs/import", json={"paths": [str(keep_wav), str(gone_wav)]})
    wait_jobs_finished(client)
    songs = {s["title"]: s for s in client.get("/songs").json()}

    lib = paths.library
    stale = lib / "renders" / "stretched" / ("0" * 32 + ".wav")
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_bytes(b"x" * 1000)
    preview = lib / "renders" / "preview" / "p.wav"
    preview.parent.mkdir(parents=True, exist_ok=True)
    preview.write_bytes(b"x" * 500)
    sources_before = {p.name for p in (lib / "sources").iterdir()}
    assert len(sources_before) == 2

    client.delete(f"/songs/{songs['Gone']['id']}")
    storage = client.get("/system/storage").json()
    assert storage["cleanable_bytes"] >= 1500
    freed = client.post("/system/cleanup").json()["freed_bytes"]
    assert freed == pytest.approx(storage["cleanable_bytes"])

    assert not stale.exists() and not preview.parent.exists()
    remaining = {p.name for p in (lib / "sources").iterdir()}
    assert len(remaining) == 1 and remaining < sources_before
    # The kept song still plays and has its waveform.
    keep_id = songs["Keep"]["id"]
    assert client.get(f"/songs/{keep_id}/audio").status_code == 200
    assert client.get(f"/songs/{keep_id}/peaks").status_code == 200
    assert client.get("/system/storage").json()["cleanable_bytes"] == 0
