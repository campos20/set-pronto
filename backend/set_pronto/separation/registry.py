"""Model registry (registry.yaml): what can be downloaded, from where, and how to run it."""

from __future__ import annotations

from functools import lru_cache
from importlib import resources
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

from ..core.errors import NotFound
from ..core.hashing import cache_key

Mode = Literal["instrumental", "karaoke", "stems", "chords", "notes"]
Tier = Literal["fast", "best"]
SeparationMode = Literal["instrumental", "keep_backing_vocals", "stems", "original"]
MODES: tuple[Mode, ...] = ("instrumental", "karaoke", "stems", "chords", "notes")
# Modes whose models separate audio; the others analyze it for lead sheets (mode -> engine).
SEPARATION_MODES: tuple[Mode, ...] = ("instrumental", "karaoke", "stems")
ANALYSIS_ENGINES = {"chords": "chordnet", "notes": "basicpitch"}
# Stem names a model may produce (also the API's stem names and the stems' file names).
STEM_NAMES = ("instrumental", "vocals", "drums", "bass", "other")

HF_RESOLVE = "https://huggingface.co/{repo}/resolve/{revision}/{path}"


class HfSource(BaseModel):
    repo: str
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")  # a commit, never a branch
    path: str | None = None  # defaults to the file name


class ModelFile(BaseModel):
    name: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(gt=0)
    hf: HfSource | None = None
    url: str | None = None

    @model_validator(mode="after")
    def one_source(self) -> ModelFile:
        if (self.hf is None) == (self.url is None):
            raise ValueError(f"{self.name}: exactly one of 'hf' or 'url' is required")
        if self.url and not self.url.startswith("https://"):
            raise ValueError(f"{self.name}: url must be https")
        return self

    @property
    def download_url(self) -> str:
        if self.hf:
            return HF_RESOLVE.format(
                repo=self.hf.repo, revision=self.hf.revision, path=self.hf.path or self.name
            )
        assert self.url
        return self.url


class ModelSpec(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    version: int = Field(ge=1)
    label_key: str
    mode: Mode
    tier: Tier
    engine: Literal["audio_separator", "chordnet", "basicpitch"]
    arch: str
    entry_file: str
    outputs: dict[str, str]
    min_ram_gb: float
    # Inference loops the engine runs per song (progress is split across them).
    engine_passes: int = Field(default=1, ge=1)
    license: str
    source_url: str
    files: list[ModelFile] = Field(min_length=1)

    @model_validator(mode="after")
    def check(self) -> ModelSpec:
        names = [f.name for f in self.files]
        if self.entry_file not in names:
            raise ValueError(f"{self.id}: entry_file must be one of its files")
        unknown = set(self.outputs) - set(STEM_NAMES)
        if unknown:
            raise ValueError(f"{self.id}: unknown stem names {sorted(unknown)}")
        analysis_engine = ANALYSIS_ENGINES.get(self.mode)
        if analysis_engine:
            if self.outputs or self.engine != analysis_engine:
                raise ValueError(f"{self.id}: {self.mode} models use {analysis_engine}, no outputs")
        elif self.engine in ANALYSIS_ENGINES.values():
            raise ValueError(f"{self.id}: the {self.engine} engine does not separate audio")
        elif self.mode == "stems":
            if len(self.outputs) < 2 or "instrumental" in self.outputs:
                raise ValueError(f"{self.id}: a stems model maps two or more instrument stems")
        elif set(self.outputs) != {"instrumental", "vocals"}:
            raise ValueError(f"{self.id}: outputs must map 'instrumental' and 'vocals'")
        return self

    @property
    def stems(self) -> list[str]:
        """Stem names in registry order (the order the mixer shows them)."""
        return list(self.outputs)

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def revision(self) -> str:
        """Identity of the output this model produces: changes with files or version."""
        return cache_key(self.id, self.version, *sorted(f.sha256 for f in self.files))


class Registry(BaseModel):
    schema_: int = Field(alias="schema")
    shared_files: dict[str, list[ModelFile]] = {}
    models: list[ModelSpec]

    @model_validator(mode="after")
    def unique_ids(self) -> Registry:
        ids = [m.id for m in self.models]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate model ids")
        for mode in MODES:
            for tier in ("fast", "best"):
                if sum(1 for m in self.models if m.mode == mode and m.tier == tier) > 1:
                    raise ValueError(f"more than one model for {mode}/{tier}")
        return self

    def get(self, model_id: str) -> ModelSpec:
        for m in self.models:
            if m.id == model_id:
                return m
        raise NotFound("model_unknown", model_id=model_id)

    def shared_for(self, model: ModelSpec) -> list[ModelFile]:
        return self.shared_files.get(model.engine, [])

    def analysis_model(self, mode: Mode) -> ModelSpec:
        """The model of an analysis mode ("chords", "notes") used for lead sheets."""
        for m in self.models:
            if m.mode == mode:
                return m
        raise NotFound("model_unavailable", mode=mode, tier="fast")

    def chord_model(self) -> ModelSpec:
        return self.analysis_model("chords")

    def notes_model(self) -> ModelSpec:
        return self.analysis_model("notes")

    def model_for(self, separation_mode: SeparationMode, tier: Tier) -> ModelSpec | None:
        """Model used for a song's settings. None when no separation is needed ('original')."""
        if separation_mode == "original":
            return None
        mode: Mode = {"keep_backing_vocals": "karaoke", "stems": "stems"}.get(
            separation_mode, "instrumental"
        )  # type: ignore[assignment]
        for m in self.models:
            if m.mode == mode and m.tier == tier:
                return m
        raise NotFound("model_unavailable", mode=mode, tier=tier)


def parse_registry(text: str) -> Registry:
    return Registry.model_validate(yaml.safe_load(text))


@lru_cache(maxsize=1)
def load_registry() -> Registry:
    text = resources.files("set_pronto.separation").joinpath("registry.yaml").read_text("utf-8")
    return parse_registry(text)
