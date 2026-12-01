"""Non-destructive edit lists and how they are applied at render time.

An edit list is the ordered set of *kept* segments of a song. Positions are stored in
**source time** (seconds of the original song), so they stay valid when the tempo changes; fades
are durations in **output time** (what you hear). Trim start/end, split, delete region and the
"ending" helper all reduce to editing this list. An empty list means "the whole song, untouched".
"""

from __future__ import annotations

import json

import numpy as np
from pydantic import BaseModel, Field, model_validator

EDITS_VERSION = 1
# Short fade at every cut so joins never click (output time).
JOIN_FADE_S = 0.010
MIN_SEGMENT_S = 0.05
MAX_FADE_S = 30.0


class Segment(BaseModel):
    src_start: float = Field(ge=0)
    src_end: float = Field(gt=0)
    fade_in_s: float = Field(default=0, ge=0, le=MAX_FADE_S)
    fade_out_s: float = Field(default=0, ge=0, le=MAX_FADE_S)

    @model_validator(mode="after")
    def ordered(self) -> Segment:
        if self.src_end - self.src_start < MIN_SEGMENT_S:
            raise ValueError("segment too short")
        return self


class EditList(BaseModel):
    version: int = EDITS_VERSION
    segments: list[Segment] = []

    @model_validator(mode="after")
    def non_overlapping(self) -> EditList:
        for a, b in zip(self.segments, self.segments[1:], strict=False):
            if b.src_start < a.src_end - 1e-6:
                raise ValueError("segments must be sorted and must not overlap")
        return self

    def canonical(self) -> str:
        """Stable text for cache keys (rounded to the sample-ish precision that matters)."""
        data = [
            [
                round(s.src_start, 4),
                round(s.src_end, 4),
                round(s.fade_in_s, 4),
                round(s.fade_out_s, 4),
            ]
            for s in self.segments
        ]
        return json.dumps({"v": self.version, "s": data}, separators=(",", ":"))

    def resolved(self, source_duration_s: float) -> list[Segment]:
        """Segments clipped to the song; the whole song when the list is empty."""
        if not self.segments:
            return [Segment(src_start=0, src_end=source_duration_s)]
        out = []
        for s in self.segments:
            end = min(s.src_end, source_duration_s)
            if end - s.src_start >= MIN_SEGMENT_S:
                out.append(s.model_copy(update={"src_end": end}))
        return out

    def output_duration(self, source_duration_s: float, tempo_ratio: float) -> float:
        return sum(s.src_end - s.src_start for s in self.resolved(source_duration_s)) / tempo_ratio


def parse_edits(text: str | None) -> EditList:
    return EditList.model_validate_json(text) if text else EditList()


def to_output_time(src_t: float, tempo_ratio: float) -> float:
    """A faster tempo (ratio > 1) makes everything happen earlier."""
    return src_t / tempo_ratio


def to_source_time(out_t: float, tempo_ratio: float) -> float:
    return out_t * tempo_ratio


def fade_curve(n: int, fade_in: bool) -> np.ndarray:
    """Equal-power (sine) fade of n samples."""
    if n <= 0:
        return np.ones(0, dtype=np.float32)
    x = (np.arange(n, dtype=np.float64) + 0.5) / n
    curve = np.sin(x * np.pi / 2) if fade_in else np.cos(x * np.pi / 2)
    return curve.astype(np.float32)


def apply_edits(
    audio: np.ndarray, sample_rate: int, edits: EditList, tempo_ratio: float
) -> np.ndarray:
    """Render an edit list on audio that has already been time-stretched by `tempo_ratio`.

    `audio` is (frames, channels) float32 in output time; segment positions are converted from
    source time. Returns the concatenated kept segments with their fades applied.
    """
    frames = audio.shape[0]
    source_duration = frames / sample_rate * tempo_ratio
    segments = edits.resolved(source_duration)
    join = round(JOIN_FADE_S * sample_rate)
    parts: list[np.ndarray] = []
    for i, seg in enumerate(segments):
        a = min(frames, round(to_output_time(seg.src_start, tempo_ratio) * sample_rate))
        b = min(frames, round(to_output_time(seg.src_end, tempo_ratio) * sample_rate))
        chunk = audio[a:b].astype(np.float32, copy=True)
        n = chunk.shape[0]
        if n == 0:
            continue
        fade_in = round(seg.fade_in_s * sample_rate)
        fade_out = round(seg.fade_out_s * sample_rate)
        # Cuts get at least a short anti-click fade (not the very start/end of an untouched song).
        if i > 0 or seg.src_start > 0:
            fade_in = max(fade_in, join)
        if i < len(segments) - 1 or b < frames:
            fade_out = max(fade_out, join)
        # Fades never overlap each other: shrink them proportionally if the segment is short.
        if fade_in + fade_out > n:
            scale = n / (fade_in + fade_out)
            fade_in, fade_out = int(fade_in * scale), int(fade_out * scale)
        if fade_in:
            chunk[:fade_in] *= fade_curve(fade_in, True)[:, None]
        if fade_out:
            chunk[n - fade_out :] *= fade_curve(fade_out, False)[:, None]
        parts.append(chunk)
    if not parts:
        return np.zeros((0, audio.shape[1]), dtype=np.float32)
    return np.concatenate(parts, axis=0)
