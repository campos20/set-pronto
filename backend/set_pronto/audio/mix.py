"""Mixing stems at given volumes, streamed block by block (no whole song per stem in memory)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

BLOCK = 1 << 18  # ~6 s at 44.1 kHz


def mix_files(inputs: list[tuple[Path, float]], dest: Path) -> Path:
    """Write the sum of `volume * stem` for every (path, volume) to `dest` (float WAV).

    Stems may differ by a few samples in length: the mix is as long as the longest one. Muted stems
    (volume 0) are skipped, but still count for the length and format.
    """
    if not inputs:
        raise ValueError("nothing to mix")
    files = [sf.SoundFile(str(p)) for p, _ in inputs]
    try:
        sr = files[0].samplerate
        channels = max(f.channels for f in files)
        frames = max(f.frames for f in files)
        if any(f.samplerate != sr for f in files):
            raise ValueError("stems have different sample rates")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.stem + ".tmp.wav")
        with sf.SoundFile(str(tmp), "w", sr, channels, subtype="FLOAT") as out:
            for start in range(0, frames, BLOCK):
                n = min(BLOCK, frames - start)
                acc = np.zeros((n, channels), dtype=np.float32)
                for f, (_, volume) in zip(files, inputs, strict=True):
                    if volume <= 0:
                        continue
                    block = f.read(n, dtype="float32", always_2d=True)
                    if block.shape[1] != channels:  # mono stem in a stereo mix
                        block = np.repeat(block[:, :1], channels, axis=1)
                    acc[: block.shape[0]] += volume * block
                out.write(acc)
        tmp.replace(dest)
    finally:
        for f in files:
            f.close()
    return dest
