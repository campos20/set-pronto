"""Install the latest yt-dlp release into the cache ("Update downloader").

YouTube changes often and breaks downloaders, so this deliberately does not follow the 14-day rule
used for build dependencies. The binary is verified against the release's SHA2-256SUMS and must run
before it replaces the previous copy. The app bundle is never modified (that would break its code
signature on macOS).
"""

from __future__ import annotations

import hashlib
import os
import platform
import subprocess
import sys
from typing import Any

import requests

from ...core.errors import AppError
from ...core.selfcmd import no_window_kwargs
from ...youtube.download import downloader_version, updated_downloader_file

LATEST = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"


def asset_name() -> str:
    if sys.platform == "darwin":
        return "yt-dlp_macos"
    if sys.platform == "win32":
        return "yt-dlp.exe"
    return "yt-dlp_linux_aarch64" if platform.machine() in ("aarch64", "arm64") else "yt-dlp_linux"


def run(ctx) -> dict[str, Any]:
    try:
        release = requests.get(
            LATEST, timeout=30, headers={"Accept": "application/vnd.github+json"}
        ).json()
        tag = release["tag_name"]
        assets = {a["name"]: a["browser_download_url"] for a in release["assets"]}
    except Exception as exc:
        raise AppError("network_error", str(exc)) from exc
    current = downloader_version(ctx.paths)
    if current == tag:
        return {"version": tag, "updated": False}
    name = asset_name()
    if name not in assets or "SHA2-256SUMS" not in assets:
        raise AppError("downloader_update_failed", f"asset {name} not in release {tag}")
    try:
        sums = requests.get(assets["SHA2-256SUMS"], timeout=30).text
        expected = next(
            line.split()[0] for line in sums.splitlines() if line.strip().endswith(" " + name)
        )
        ctx.progress(0.1)
        resp = requests.get(assets[name], timeout=60, stream=True)
        resp.raise_for_status()
        dest = updated_downloader_file(ctx.paths)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".new")
        digest = hashlib.sha256()
        total = int(resp.headers.get("content-length") or 0) or 1
        done = 0
        with tmp.open("wb") as out:
            for chunk in resp.iter_content(1 << 20):
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                ctx.progress(0.1 + 0.8 * min(done / total, 1))
    except (requests.RequestException, StopIteration) as exc:
        raise AppError("network_error", str(exc)) from exc
    if digest.hexdigest() != expected:
        tmp.unlink(missing_ok=True)
        raise AppError("downloader_update_failed", "checksum mismatch")
    os.chmod(tmp, 0o755)
    try:
        version = subprocess.run(
            [str(tmp), "--version"],
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
            **no_window_kwargs(),
        ).stdout.strip()
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        raise AppError("downloader_update_failed", f"new binary does not run: {exc}") from exc
    tmp.replace(dest)
    return {"version": version, "updated": True, "previous": current}
