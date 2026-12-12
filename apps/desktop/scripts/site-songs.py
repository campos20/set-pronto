"""Synthesize the demo songs shown in the website screenshots (see site-screenshots.mjs).

    backend/.venv/bin/python apps/desktop/scripts/site-songs.py <out-dir> <title>...

Generated, so there is no copyrighted music and no audio in git: drums, bass, chords and a
voice-like lead, with quiet and loud sections so the waveforms look like real songs.
"""

import sys
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100
# (tempo, key in semitones from C, chord degrees, bars)
SONGS = [
    (104, 7, [0, 7, 9, 5], 84),
    (92, 2, [0, 9, 5, 7], 88),
    (120, 9, [0, 5, 7, 5], 112),
    (76, 4, [0, 4, 5, 7], 64),
]
MINOR = {2, 4, 9}


def hz(midi: float) -> float:
    return 440 * 2 ** ((midi - 69) / 12)


def saw(freq: np.ndarray | float, n: int, harmonics: int) -> np.ndarray:
    phase = 2 * np.pi * np.cumsum(np.broadcast_to(freq, n)) / SR
    return sum(np.sin(h * phase) / h for h in range(1, harmonics + 1))


def song(tempo: int, key: int, degrees: list[int], bars: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    beat = int(SR * 60 / tempo)
    bar = beat * 4
    out = np.zeros(bar * bars + SR)
    t = np.arange(beat) / SR
    kick = np.sin(2 * np.pi * (50 * t + 12 * (1 - np.exp(-t * 30)))) * np.exp(-t * 9)
    snare = rng.normal(size=beat) * np.exp(-t * 16) * 0.45 + np.sin(2 * np.pi * 190 * t) * np.exp(-t * 22) * 0.5
    hat = np.diff(rng.normal(size=beat // 2 + 1)) * np.exp(-t[: beat // 2] * 60) * 0.16
    for b in range(bars):
        section = (b // 8) % 4  # verse, verse, chorus, bridge
        loud = [0.6, 0.72, 1.0, 0.45][section] if 4 <= b < bars - 4 else 0.35
        start = b * bar
        degree = degrees[b % len(degrees)]
        root = 48 + (key + degree) % 12
        third = 3 if degree in MINOR else 4
        mix = np.zeros(bar)
        tb = np.arange(bar) / SR
        chord = sum(saw(hz(root + 12 + i), bar, 6) for i in (0, third, 7))
        mix += chord * 0.07 * (0.5 + 0.5 * np.exp(-tb * 1.5))
        for q in range(4):
            s = q * beat
            mix[s : s + beat] += saw(hz(root - 12), beat, 5) * np.exp(-t * 3) * 0.28
            if 4 <= b < bars - 2:
                mix[s : s + beat] += (kick if q % 2 == 0 else snare) * 0.75
                for half in (0, beat // 2):
                    mix[s + half : s + half + len(hat)] += hat
            if 4 <= b < bars - 4 and section != 3:
                note = root + 24 + [0, third, 7, third][(q + b) % 4]
                vibrato = hz(note) * (1 + 0.012 * np.sin(2 * np.pi * 5.5 * t))
                envelope = np.minimum(t * 20, 1) * np.minimum((t[-1] - t) * 12, 1)
                mix[s : s + beat] += saw(vibrato, beat, 8) * envelope * 0.14
        out[start : start + bar] += mix * loud
    return out / np.abs(out).max() * 0.8


out_dir = Path(sys.argv[1])
out_dir.mkdir(parents=True, exist_ok=True)
for i, title in enumerate(sys.argv[2:]):
    sf.write(out_dir / f"{title}.wav", song(*SONGS[i % len(SONGS)], seed=i), SR)
