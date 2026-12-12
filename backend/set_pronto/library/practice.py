"""Practice mode: learning a song by ear, playing along with the original recording.

It has its own key, speed and loop, saved with the song and independent of what the song will sound
like in the show. The audio is always the original (no separation, no edits), so nothing has to be
prepared first; a changed key/speed is the regular `stretched` stage of the source.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator

from .pipeline import Settings


class PracticeLoop(BaseModel):
    """The part on repeat, in source seconds (so it stays in place at any speed)."""

    start_s: float = Field(ge=0)
    end_s: float = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> PracticeLoop:
        if self.end_s <= self.start_s:
            raise ValueError("loop ends before it starts")
        return self


class PracticeSettings(BaseModel):
    pitch_semitones: float = Field(default=0, ge=-12, le=12)
    tempo_ratio: float = Field(default=1, ge=0.5, le=1.5)
    loop: PracticeLoop | None = None


def parse_practice(text: str | None) -> PracticeSettings:
    try:
        return PracticeSettings.model_validate_json(text or "{}")
    except ValidationError:
        return PracticeSettings()


def render_settings(song: Any) -> Settings:
    """The pipeline settings whose `stretched` stage is the practice audio."""
    practice = parse_practice(song["practice_json"])
    return Settings(
        source_sha256=song["source_sha256"],
        source_ext=song["ext"],
        separation_mode="original",
        quality=song["quality"],
        pitch_semitones=practice.pitch_semitones,
        tempo_ratio=practice.tempo_ratio,
        preserve_formants=True,  # the vocals are in there
        edits_json="{}",
    )
