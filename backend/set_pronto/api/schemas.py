"""Response/request models (they also define the renderer's generated TypeScript types)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from ..audio.edits import EditList

SeparationStatus = Literal["not_needed", "none", "queued", "running", "ready", "failed"]
RenderStatus = Literal["none", "blocked", "queued", "running", "ready", "failed"]
JobStatus = Literal["queued", "running", "done", "failed", "cancelled"]
# edit_base: the audio the editor works on (after pitch/tempo); final: after the edit list too.
Stem = Literal["original", "instrumental", "vocals", "edit_base", "final"]


class SeparationState(BaseModel):
    status: SeparationStatus
    model_id: str | None = None
    job_id: str | None = None
    progress: float | None = None
    eta_s: float | None = None
    error_code: str | None = None
    stems: list[str] = []
    model_installed: bool | None = None
    waiting_for_model: bool = False


class RenderState(BaseModel):
    status: RenderStatus
    job_id: str | None = None
    progress: float | None = None
    eta_s: float | None = None
    error_code: str | None = None


class Song(BaseModel):
    id: str
    title: str
    artist: str | None
    duration_s: float | None
    original_filename: str
    separation_mode: Literal["instrumental", "keep_backing_vocals", "original"]
    quality: Literal["fast", "best"]
    created_at: str
    separation: SeparationState
    pitch_semitones: float
    tempo_ratio: float
    preserve_formants: bool
    bpm: float | None
    edits: EditList
    output_duration_s: float
    stretched: RenderState
    final: RenderState


class SongUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    artist: str | None = Field(default=None, max_length=200)
    separation_mode: Literal["instrumental", "keep_backing_vocals", "original"] | None = None
    quality: Literal["fast", "best"] | None = None
    pitch_semitones: float | None = Field(default=None, ge=-12, le=12)
    tempo_ratio: float | None = Field(default=None, ge=0.5, le=1.5)
    preserve_formants: bool | None = None
    edits: EditList | None = None


class RenderRequest(BaseModel):
    target: Literal["stretched", "final"]


class RenderRequestResult(BaseModel):
    status: Literal["ready", "queued", "running"]
    job_id: str | None = None


class Beats(BaseModel):
    status: Literal["ready", "pending"]
    bpm: float | None
    beats: list[float]


class ImportRequest(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=500)


class Rejected(BaseModel):
    path: str
    error_code: str


class ImportResult(BaseModel):
    batch_id: str
    job_ids: list[str]
    rejected: list[Rejected]


class SeparationRequest(BaseModel):
    allow_download: bool = False


class SeparationRequestResult(BaseModel):
    status: Literal["ready", "queued", "running"]
    job_id: str | None = None


class Model(BaseModel):
    id: str
    label_key: str
    mode: Literal["instrumental", "karaoke"]
    tier: Literal["fast", "best"]
    arch: str
    license: str
    source_url: str
    download_bytes: int
    installed: bool
    size_on_disk: int
    download_job_id: str | None
    low_memory_warning: bool


class Job(BaseModel):
    id: str
    type: str
    status: JobStatus
    progress: float
    eta_s: float | None
    attempts: int
    error_code: str | None
    payload: dict[str, Any]
    result: dict[str, Any] | None
    depends_on: list[str]
    batch_id: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None


class JobRef(BaseModel):
    job_id: str


class ErrorBody(BaseModel):
    error_code: str
    details: dict[str, Any] = {}
