"""Model registry (registry.yaml): what can be downloaded, from where, and how to run it."""

from __future__ import annotations

from functools import lru_cache
from importlib import resources
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

from ..core.errors import NotFound
from ..core.hashing import cache_key

Mode = Literal["instrumental", "karaoke"]
Tier = Literal["fast", "best"]
SeparationMode = Literal["instrumental", "keep_backing_vocals", "original"]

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
    engine: Literal["audio_separator"]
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
        if not {"instrumental", "vocals"} <= set(self.outputs):
            raise ValueError(f"{self.id}: outputs must map 'instrumental' and 'vocals'")
        return self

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
        for mode in ("instrumental", "karaoke"):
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

    def model_for(self, separation_mode: SeparationMode, tier: Tier) -> ModelSpec | None:
        """Model used for a song's settings. None when no separation is needed ('original')."""
        if separation_mode == "original":
            return None
        mode: Mode = "karaoke" if separation_mode == "keep_backing_vocals" else "instrumental"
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
