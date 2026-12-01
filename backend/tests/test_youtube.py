import os
import shutil
import stat
import sys
from pathlib import Path

import pytest

from set_pronto.core.errors import AppError
from set_pronto.youtube.download import classify_error, clean_artist, clean_title, normalize_url
from tests.test_library_api import wait_jobs_finished

VID = "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "url",
    [
        f"https://www.youtube.com/watch?v={VID}",
        f"youtube.com/watch?v={VID}&list=PL123&index=4",  # playlist link: just this video
        f"https://youtu.be/{VID}?si=abc",
        f"https://m.youtube.com/watch?v={VID}",
        f"https://music.youtube.com/watch?v={VID}&feature=share",
        f"https://www.youtube.com/shorts/{VID}",
    ],
)
def test_accepts_youtube_video_links(url):
    assert normalize_url(url) == f"https://www.youtube.com/watch?v={VID}"


@pytest.mark.parametrize(
    "url",
    [
        f"https://www.youtube.com.evil.com/watch?v={VID}",
        f"https://vimeo.com/{VID}",
        "https://www.youtube.com/playlist?list=PL123",
        "https://www.youtube.com/watch?v=short",
        "file:///etc/passwd",
        "not a url",
    ],
)
def test_rejects_other_links(url):
    with pytest.raises(AppError) as err:
        normalize_url(url)
    assert err.value.error_code == "url_invalid"


def test_title_and_artist_cleanup():
    assert clean_title("Minha Canção (Official Music Video)") == "Minha Canção"
    assert clean_title("Song [Lyrics]") == "Song"
    assert clean_title("Song (Ao Vivo)") == "Song (Ao Vivo)"  # meaningful, kept
    assert clean_artist("Banda - Topic") == "Banda"
    assert clean_artist("BandaVEVO") == "Banda"


def test_error_classification():
    assert classify_error("ERROR: Video unavailable") == "youtube_unavailable"
    assert classify_error("File is larger than max-filesize") == "download_too_large"
    assert (
        classify_error("Unable to download webpage: <urlopen error timed out>") == "network_error"
    )
    assert classify_error("ERROR: Signature extraction failed") == "youtube_failed"


@pytest.fixture
def fake_ytdlp(paths):
    dest = paths.cache / "bin" / ("yt-dlp.exe" if sys.platform == "win32" else "yt-dlp")
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = Path(__file__).with_name("fake_ytdlp.py")
    text = src.read_text().replace("#!/usr/bin/env python3", f"#!{sys.executable}", 1)
    dest.write_text(text)
    dest.chmod(dest.stat().st_mode | stat.S_IEXEC)
    yield dest
    shutil.rmtree(dest.parent, ignore_errors=True)


@pytest.mark.skipif(os.name == "nt", reason="shebang script")
def test_import_from_link(client, fake_ytdlp):
    assert client.get("/system/downloader").json() == {"version": "2099.01.01", "updated": True}
    r = client.post("/songs/import-url", json={"url": f"https://youtu.be/{VID}"})
    assert r.status_code == 200
    jobs = wait_jobs_finished(client)
    job = next(j for j in jobs if j["id"] == r.json()["job_id"])
    assert job["status"] == "done", job
    song = client.get("/songs").json()[0]
    assert song["title"] == "Minha Canção" and song["artist"] == "Banda Exemplo"

    bad = client.post("/songs/import-url", json={"url": "https://vimeo.com/123"})
    assert bad.status_code == 400 and bad.json()["error_code"] == "url_invalid"

    r = client.post("/songs/import-url", json={"url": "https://youtu.be/AAAAAAAAAAA"})
    jobs = wait_jobs_finished(client)
    failed = next(j for j in jobs if j["id"] == r.json()["job_id"])
    assert failed["status"] == "failed" and failed["error_code"] == "youtube_unavailable"
