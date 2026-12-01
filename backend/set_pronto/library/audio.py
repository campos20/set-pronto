"""Reading audio files: metadata, tags and waveform peaks."""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from ..core.binaries import find_tool
from ..core.errors import AppError
from ..core.selfcmd import no_window_kwargs

log = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".aif", ".aiff"}
PEAKS_PER_SECOND = 50
PEAKS_VERSION = 1


@dataclass(frozen=True)
class AudioInfo:
    duration_s: float
    sample_rate: int
    channels: int


def probe(path: Path) -> AudioInfo:
    try:
        info = sf.info(str(path))
        if info.frames > 0:
            return AudioInfo(info.frames / info.samplerate, info.samplerate, info.channels)
    except Exception:
        pass  # not readable by libsndfile (e.g. m4a): ask ffprobe
    ffprobe = find_tool("ffprobe")
    if not ffprobe:
        raise AppError("audio_unreadable", "ffprobe not available")
    try:
        out = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=sample_rate,channels:format=duration",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
            **no_window_kwargs(),
        ).stdout
        data = json.loads(out)
        stream = data["streams"][0]
        return AudioInfo(
            float(data["format"]["duration"]), int(stream["sample_rate"]), int(stream["channels"])
        )
    except Exception as exc:
        raise AppError("audio_unreadable", str(exc)) from exc


def read_tags(path: Path) -> tuple[str | None, str | None]:
    """(title, artist) from the file's tags, if any."""
    try:
        import mutagen

        f = mutagen.File(str(path), easy=True)
        if not f or not f.tags:
            return None, None

        def first(key: str) -> str | None:
            values = f.tags.get(key)
            value = values[0].strip() if values else ""
            return value or None

        return first("title"), first("artist")
    except Exception:
        log.debug("No tags for %s", path, exc_info=True)
        return None, None


def _decode_mono(path: Path, sample_rate: int = 22050) -> tuple[np.ndarray, int]:
    """Mono float32 samples for display purposes."""
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        return data.mean(axis=1), sr
    except Exception:
        pass
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        raise AppError("audio_unreadable", "ffmpeg not available")
    try:
        raw = subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                str(path),
                "-f",
                "f32le",
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                "-",
            ],
            capture_output=True,
            check=True,
            timeout=600,
            **no_window_kwargs(),
        ).stdout
    except Exception as exc:
        raise AppError("audio_unreadable", str(exc)) from exc
    return np.frombuffer(raw, dtype=np.float32), sample_rate


def compute_peaks(samples: np.ndarray, sample_rate: int) -> list[float]:
    """Interleaved [min, max] per bucket at PEAKS_PER_SECOND, rounded for compact JSON."""
    bucket = max(1, sample_rate // PEAKS_PER_SECOND)
    n = len(samples) // bucket
    if n == 0:
        return []
    frames = samples[: n * bucket].reshape(n, bucket)
    mins = np.clip(frames.min(axis=1), -1, 1)
    maxs = np.clip(frames.max(axis=1), -1, 1)
    out = np.empty(2 * n, dtype=np.float32)
    out[0::2], out[1::2] = mins, maxs
    return [round(float(v), 3) for v in out]


def write_peaks(audio_path: Path, dest: Path) -> None:
    samples, sr = _decode_mono(audio_path)
    payload = {
        "version": PEAKS_VERSION,
        "peaks_per_second": PEAKS_PER_SECOND,
        "duration_s": len(samples) / sr if sr else 0,
        "data": compute_peaks(samples, sr),
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    tmp.replace(dest)


# ---- decoding for processing ------------------------------------------------------------------

WORKING_SAMPLE_RATE = 44100


def _ffmpeg() -> str:
    exe = find_tool("ffmpeg")
    if not exe:
        raise AppError("audio_unreadable", "ffmpeg not available")
    return exe


def decode_to_wav(
    src: Path, dest: Path, start_s: float | None = None, duration_s: float | None = None
) -> Path:
    """Decode any supported file to 44.1 kHz stereo float32 WAV (the working format)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.stem + ".tmp.wav")
    cmd = [_ffmpeg(), "-v", "error", "-y"]
    if start_s is not None:
        cmd += ["-ss", f"{start_s:.3f}"]
    cmd += ["-i", str(src)]
    if duration_s is not None:
        cmd += ["-t", f"{duration_s:.3f}"]
    cmd += ["-ac", "2", "-ar", str(WORKING_SAMPLE_RATE), "-c:a", "pcm_f32le", str(tmp)]
    try:
        subprocess.run(cmd, capture_output=True, check=True, timeout=900, **no_window_kwargs())
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        raise AppError("audio_unreadable", str(exc)) from exc
    tmp.replace(dest)
    return dest


def read_audio(path: Path) -> tuple[np.ndarray, int]:
    """(frames, channels) float32 samples. Only for files libsndfile reads (our WAV outputs)."""
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    except Exception as exc:
        raise AppError("audio_unreadable", str(exc)) from exc
    return data, sr


def write_wav(path: Path, data: np.ndarray, sample_rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + ".tmp.wav")
    sf.write(str(tmp), data, sample_rate, subtype="FLOAT")
    tmp.replace(path)


def decode_mono(path: Path, sample_rate: int = 22050) -> tuple[np.ndarray, int]:
    return _decode_mono(path, sample_rate)


def extract_excerpt(src: Path, dest: Path, start_s: float, duration_s: float) -> Path:
    """Cut [start, start + duration] into a WAV. libsndfile handles WAV/FLAC/MP3/OGG directly
    (no ffmpeg needed); other formats (e.g. M4A) go through ffmpeg."""
    try:
        info = sf.info(str(src))
        start = int(start_s * info.samplerate)
        frames = int(duration_s * info.samplerate)
        data, sr = sf.read(str(src), start=start, frames=frames, dtype="float32", always_2d=True)
    except Exception:
        return decode_to_wav(src, dest, start_s, duration_s)
    if data.shape[0] == 0:
        raise AppError("audio_unreadable", "empty excerpt")
    write_wav(dest, data, sr)
    return dest


def readable_by_libsndfile(path: Path) -> bool:
    """True for WAV/FLAC/MP3/OGG/AIFF; False for M4A/AAC and anything else libsndfile can't open."""
    try:
        return sf.info(str(path)).frames > 0
    except Exception:
        return False


def libsndfile_input(src: Path, decoded: Path) -> Path:
    """`src` itself if libsndfile can read it, otherwise a WAV decode of it (cached at `decoded`).

    Decoding only unwraps the codec (no processing), so "separate from the original audio" still
    holds. Needed because librosa >= 1.0 (used inside audio-separator) reads through libsndfile
    only and cannot open M4A/AAC, the usual format of YouTube imports.
    """
    if readable_by_libsndfile(src):
        return src
    if not decoded.is_file():
        decode_to_wav(src, decoded)
    return decoded
