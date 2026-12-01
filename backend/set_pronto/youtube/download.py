"""Download audio from YouTube with yt-dlp (bundled, or a newer copy from "Update downloader").

The user is responsible for having the rights to the content (shown in the UI before importing).
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..core.binaries import bin_dir, find_tool
from ..core.errors import AppError
from ..core.paths import AppPaths
from ..core.selfcmd import no_window_kwargs

log = logging.getLogger(__name__)

ALLOWED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}
MAX_FILESIZE = "400M"
TIMEOUT_S = 30 * 60

_TITLE_NOISE = re.compile(
    r"\s*[\(\[]\s*(official\s+(music\s+)?(video|audio|lyric\s+video|visualizer)|"
    r"(official\s+)?lyrics?(\s+video)?|audio(\s+oficial)?|v[ií]deo\s+oficial|clipe\s+oficial|"
    r"hd|hq|4k|remastered(\s+\d{4})?)\s*[\)\]]",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Download:
    path: Path
    title: str
    artist: str | None
    video_id: str
    url: str


def normalize_url(url: str) -> str:
    """Accept only YouTube video links; return a canonical single-video URL."""
    url = url.strip()
    if not re.match(r"^https?://", url):
        url = "https://" + url
    try:
        parts = urlparse(url)
    except ValueError as exc:
        raise AppError("url_invalid") from exc
    host = (parts.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise AppError("url_invalid")
    if host.endswith("youtu.be"):
        video_id = parts.path.strip("/").split("/")[0]
    elif parts.path.startswith("/shorts/") or parts.path.startswith("/live/"):
        video_id = parts.path.split("/")[2] if len(parts.path.split("/")) > 2 else ""
    else:
        video_id = (parse_qs(parts.query).get("v") or [""])[0]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
        raise AppError("url_invalid")
    return f"https://www.youtube.com/watch?v={video_id}"


def clean_title(title: str) -> str:
    cleaned = _TITLE_NOISE.sub("", title).strip(" -–|")
    return cleaned or title.strip()


def clean_artist(name: str | None) -> str | None:
    if not name:
        return None
    name = re.sub(r"\s*-\s*Topic$", "", name.strip())
    name = re.sub(r"VEVO$", "", name).strip()
    return name or None


def updated_downloader_file(paths: AppPaths) -> Path:
    """Where "Update downloader" puts a newer yt-dlp (the app bundle itself stays untouched)."""
    return paths.cache / "bin" / ("yt-dlp.exe" if sys.platform == "win32" else "yt-dlp")


def downloader_path(paths: AppPaths) -> str | None:
    """A copy updated by the user wins over the bundled one."""
    updated = updated_downloader_file(paths)
    return str(updated) if updated.is_file() else find_tool("yt-dlp")


def classify_error(stderr: str) -> str:
    text = stderr.lower()
    if "max-filesize" in text or "larger than max" in text:
        return "download_too_large"
    if any(
        s in text
        for s in (
            "video unavailable",
            "private video",
            "this video is not available",
            "has been removed",
            "sign in to confirm your age",
            "members-only",
            "not available in your country",
        )
    ):
        return "youtube_unavailable"
    if any(
        s in text
        for s in (
            "unable to download webpage",
            "name resolution",
            "timed out",
            "network is unreachable",
            "connection refused",
            "nodename nor servname",
            "getaddrinfo failed",
        )
    ):
        return "network_error"
    return "youtube_failed"


def download_audio(
    paths: AppPaths, url: str, dest_dir: Path, progress: Callable[[float], None]
) -> Download:
    exe = downloader_path(paths)
    if not exe:
        raise AppError("downloader_missing")
    url = normalize_url(url)
    dest_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        exe,
        "--ignore-config",
        "--no-playlist",
        "--no-mtime",
        "--cache-dir",
        str(paths.cache / "yt-dlp"),
        "-f",
        "bestaudio[ext=m4a]/bestaudio/best",
        "-x",
        "--newline",
        "--progress",
        "--progress-template",
        "download:@@progress %(progress._percent_str)s",
        "--print",
        "before_dl:@@meta %(.{title,uploader,channel,artist,track,id})j",
        "--print",
        "after_move:@@file %(filepath)j",
        "-o",
        str(dest_dir / "%(id)s.%(ext)s"),
        "--socket-timeout",
        "30",
        "--max-filesize",
        MAX_FILESIZE,
        url,
    ]
    if bin_dir():
        cmd[1:1] = ["--ffmpeg-location", str(bin_dir())]
    log.info("Downloading %s", url)
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        **no_window_kwargs(),
    )
    meta: dict = {}
    file_path: str | None = None
    assert proc.stdout is not None and proc.stderr is not None
    for line in proc.stdout:
        line = line.strip()
        if line.startswith("@@progress"):
            m = re.search(r"([\d.]+)%", line)
            if m:
                progress(min(float(m.group(1)) / 100, 1.0))
        elif line.startswith("@@meta "):
            meta = json.loads(line[len("@@meta ") :])
        elif line.startswith("@@file "):
            file_path = json.loads(line[len("@@file ") :])
    stderr = proc.stderr.read()
    try:
        code = proc.wait(timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        raise AppError("youtube_failed", "timeout") from exc
    if code != 0 or not file_path or not Path(file_path).is_file():
        log.warning("yt-dlp failed (exit %s): %s", code, stderr[-2000:])
        raise AppError(classify_error(stderr), stderr[-300:])
    raw_title = meta.get("track") or meta.get("title") or meta.get("id") or "YouTube"
    artist = meta.get("artist") or meta.get("uploader") or meta.get("channel")
    return Download(
        Path(file_path), clean_title(raw_title), clean_artist(artist), meta.get("id", ""), url
    )


def downloader_version(paths: AppPaths) -> str | None:
    exe = downloader_path(paths)
    if not exe:
        return None
    try:
        return subprocess.run(
            [exe, "--version"],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
            **no_window_kwargs(),
        ).stdout.strip()
    except Exception:
        return None
