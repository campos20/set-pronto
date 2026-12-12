"""Key and tuning of a recording, from how much each of the 12 notes sounds (no AI model).

Two steps, because they fail differently: which seven notes the song uses (reliable), then whether
it rests on the major key or on its relative minor, which share those notes (a guess for many songs,
so the app always shows both names).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

HOP = 1024
# Drums or noise alone fit no key: better no answer than a random one (songs fit 0.7 and up).
MIN_FIT = 0.5
# Spread of the notes' strengths over their mean: noise 0.02, songs 0.3 (0.16 under heavy noise).
MIN_CONTRAST = 0.06

# Weight of each note above the tonic. Temperley (1999): clear about the notes of the scale.
_SCALE = {
    "major": (5, 2, 3.5, 2, 4.5, 4, 2, 4.5, 2, 3.5, 1.5, 4),
    "minor": (5, 2, 3.5, 4.5, 2, 4, 2, 4.5, 3.5, 2, 1.5, 4),
}
# Albrecht & Shanahan (2013), measured on a corpus: clearer about where the tonic is.
_TONIC = {
    "major": (0.238, 0.006, 0.111, 0.006, 0.137, 0.094, 0.016, 0.214, 0.009, 0.080, 0.008, 0.081),
    "minor": (0.220, 0.006, 0.104, 0.123, 0.019, 0.103, 0.012, 0.214, 0.062, 0.022, 0.061, 0.052),
}


@dataclass(frozen=True)
class Key:
    tonic: int  # pitch class, C = 0
    mode: str  # "major" | "minor"


def _fit(notes: np.ndarray, profiles: dict[str, tuple[float, ...]], key: Key) -> float:
    return float(np.corrcoef(notes, np.roll(profiles[key.mode], key.tonic))[0, 1])


def key_of(notes: np.ndarray) -> Key | None:
    """Key that best explains the average strength of the 12 notes (C first); None for no notes."""
    if not np.all(np.isfinite(notes)) or notes.std() <= MIN_CONTRAST * notes.mean():
        return None
    keys = [Key(t, mode) for t in range(12) for mode in ("major", "minor")]
    best = max(keys, key=lambda k: _fit(notes, _SCALE, k))
    if _fit(notes, _SCALE, best) < MIN_FIT:
        return None
    other = (
        Key((best.tonic + 9) % 12, "minor")
        if best.mode == "major"
        else Key((best.tonic + 3) % 12, "major")
    )
    return max((best, other), key=lambda k: _fit(notes, _TONIC, k))


def analyze(samples: np.ndarray, sample_rate: int) -> tuple[Key | None, int | None]:
    """(key, tuning in cents from A = 440 Hz) of mono samples; (None, None) for silence."""
    import librosa

    if samples.size < sample_rate or float(np.max(np.abs(samples))) < 1e-4:
        return None, None
    tuning = float(librosa.estimate_tuning(y=samples, sr=sample_rate))
    chroma = librosa.feature.chroma_cqt(
        y=samples, sr=sample_rate, tuning=tuning, hop_length=HOP, norm=None
    )
    # Every moment counts the same, loud or quiet; silent ones do not count.
    peak = chroma.max(axis=0)
    sounding = peak > 1e-3 * peak.max()
    if not sounding.any():
        return None, None
    key = key_of((chroma[:, sounding] / peak[sounding]).mean(axis=1))
    return key, round(tuning * 100) if key else None
