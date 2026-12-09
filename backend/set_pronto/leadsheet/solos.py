"""Solo regions of a song: the parts written with notes in its lead sheet (source time)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

SOLOS_VERSION = 1
# Which audio the notes come from. "auto": the separated instruments ("other") when the song is
# split into instruments, else the instrumental, else the whole song.
SoloSource = Literal["auto", "mix", "instrumental", "vocals", "other", "bass"]
STEM_SOURCES = ("instrumental", "vocals", "other", "bass")


class SoloRegion(BaseModel):
    src_start: float = Field(ge=0)
    src_end: float = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self) -> SoloRegion:
        if self.src_end <= self.src_start:
            raise ValueError("region end must be after its start")
        return self


class SoloList(BaseModel):
    version: int = SOLOS_VERSION
    source: SoloSource = "auto"
    regions: list[SoloRegion] = Field(default=[], max_length=500)

    @model_validator(mode="after")
    def merged(self) -> SoloList:
        """Sorted, with touching or overlapping regions merged."""
        out: list[SoloRegion] = []
        for r in sorted(self.regions, key=lambda r: r.src_start):
            if out and r.src_start <= out[-1].src_end + 1e-3:
                out[-1] = SoloRegion(
                    src_start=out[-1].src_start, src_end=max(out[-1].src_end, r.src_end)
                )
            else:
                out.append(r)
        self.regions = out
        return self

    def spans(self) -> list[tuple[float, float]]:
        return [(r.src_start, r.src_end) for r in self.regions]


def parse_solos(text: str | None) -> SoloList:
    return SoloList.model_validate_json(text) if text else SoloList()


def resolve_source(source: str, available: list[str]) -> str | None:
    """The audio to transcribe: 'mix' or a stem name; None if the chosen stem is not available."""
    if source == "auto":
        return next((s for s in ("other", "instrumental") if s in available), "mix")
    if source == "mix" or source in available:
        return source
    return None
