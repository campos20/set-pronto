"""Response/request models (they also define the renderer's generated TypeScript types)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from ..audio.edits import EditList
from ..library.practice import PracticeSettings

SeparationStatus = Literal["not_needed", "none", "queued", "running", "ready", "failed"]
RenderStatus = Literal["none", "blocked", "queued", "running", "ready", "failed"]
JobStatus = Literal["queued", "running", "done", "failed", "cancelled"]
# edit_base: the audio the editor works on (after pitch/tempo); final: after the edit list too.
# drums/bass/other: stems mode only (vocals is in every separation mode).
# practice: the original at the practice mode's key and speed.
Stem = Literal[
    "original", "instrumental", "vocals", "drums", "bass", "other", "edit_base", "final", "practice"
]
StemName = Literal["instrumental", "vocals", "drums", "bass", "other"]
SeparationMode = Literal["instrumental", "keep_backing_vocals", "stems", "original"]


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
    # Only a mix of already processed stems is missing (stems mode): quick, no need to ask.
    quick: bool = False


class Practice(PracticeSettings):
    """Practice mode: its settings and the state of the audio at that key and speed."""

    audio: RenderState


LeadSheetStatus = Literal["none", "queued", "running", "done", "failed"]
TimeSignature = Literal["auto", "4/4", "3/4", "6/8"]


class LeadSheetState(BaseModel):
    """The song's latest lead sheet job (none if never made)."""

    status: LeadSheetStatus
    job_id: str | None = None
    progress: float | None = None
    eta_s: float | None = None
    error_code: str | None = None
    waiting_for_model: bool = False
    path: str | None = None  # done: where the MusicXML file was written
    bars: int | None = None
    key: str | None = None  # done: detected key, e.g. "D" or "F#m"
    time_signature: str | None = None  # done: e.g. "4/4", "3/4", "6/8"


class Song(BaseModel):
    id: str
    title: str
    artist: str | None
    duration_s: float | None
    original_filename: str
    separation_mode: SeparationMode
    quality: Literal["fast", "best"]
    created_at: str
    separation: SeparationState
    pitch_semitones: float
    tempo_ratio: float
    preserve_formants: bool
    bpm: float | None
    edits: EditList
    # Stems mode: volume of every stem in the show mix (1 = as separated, 0 = muted).
    stem_volumes: dict[str, float] = {}
    output_duration_s: float
    stretched: RenderState
    final: RenderState
    leadsheet: LeadSheetState
    practice: Practice
    setlist_count: int


class SongKey(BaseModel):
    tonic: int = Field(ge=0, le=11)  # pitch class, C = 0
    mode: Literal["major", "minor"]


class SongUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    artist: str | None = Field(default=None, max_length=200)
    separation_mode: SeparationMode | None = None
    quality: Literal["fast", "best"] | None = None
    pitch_semitones: float | None = Field(default=None, ge=-12, le=12)
    tempo_ratio: float | None = Field(default=None, ge=0.5, le=1.5)
    preserve_formants: bool | None = None
    edits: EditList | None = None
    # Stems mode: only the stems given change.
    stem_volumes: dict[StemName, Annotated[float, Field(ge=0, le=2)]] | None = None
    practice: PracticeSettings | None = None  # replaces all of the practice settings
    # Key of the original recording, corrected by the user; null goes back to the detected one.
    key: SongKey | None = None


class RenderRequest(BaseModel):
    target: Literal["stretched", "final", "practice"]


class RenderRequestResult(BaseModel):
    status: Literal["ready", "queued", "running"]
    job_id: str | None = None


class Beats(BaseModel):
    status: Literal["ready", "pending"]
    bpm: float | None
    beats: list[float]


class SongInfo(BaseModel):
    """What is known about the original recording (the renderer works out the show's values)."""

    status: Literal["ready", "pending", "failed"]  # of key and tuning, found by listening to it
    key: SongKey | None = None  # the user's correction, else the detected one
    key_corrected: bool = False
    detected_key: SongKey | None = None
    tuning_cents: int | None = None  # from A = 440 Hz
    format: str  # e.g. "MP3"
    sample_rate: int | None
    channels: int | None
    origin_url: str | None  # YouTube imports
    added_at: str
    setlists: list[str]  # names of the setlists it is in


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


class SaveOriginalRequest(BaseModel):
    # Absolute path of the file to write (chosen by the user in a save dialog).
    dest_path: str = Field(min_length=1, max_length=4096)


class SavedFile(BaseModel):
    path: str


class LeadSheetRequest(BaseModel):
    # Absolute path of the .musicxml file to write (chosen by the user in a save dialog).
    dest_path: str = Field(min_length=1, max_length=4096)
    allow_download: bool = False
    # "auto" detects 4/4 or 3/4 from the chords; 6/8 is only used when chosen.
    time_signature: TimeSignature = "auto"


class LeadSheetRequestResult(BaseModel):
    status: Literal["queued", "running"]
    job_id: str


class Model(BaseModel):
    id: str
    label_key: str
    mode: Literal["instrumental", "karaoke", "stems", "chords"]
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


# ---- setlists -------------------------------------------------------------------------------

BetweenSongs = Literal["stop", "auto"]


class Loudness(BaseModel):
    lufs_before: float | None
    tp_before: float | None
    lufs_after: float | None
    tp_after: float | None
    gain_db: float | None


class SetlistSong(BaseModel):
    id: str
    title: str
    artist: str | None
    separation_mode: str
    pitch_semitones: float
    tempo_ratio: float
    edited: bool


class SetlistStem(BaseModel):
    name: StemName
    volume: float


class SetlistItem(BaseModel):
    id: str
    position: int
    between_override: BetweenSongs | None
    song: SetlistSong
    duration_s: float
    status: RenderStatus
    step: str | None = None  # what is running for this song: "separate" | "render" | ...
    job_id: str | None = None
    progress: float | None = None
    eta_s: float | None = None
    error_code: str | None = None
    loudness: Loudness | None = None
    # Stems mode: the show plays every stem (audio ?stem=<name>) at these volumes; empty otherwise.
    stems: list[SetlistStem] = []


class Setlist(BaseModel):
    id: str
    name: str
    between_songs: BetweenSongs
    gap_s: float
    target_lufs: float
    target_tp: float
    created_at: str
    updated_at: str
    items: list[SetlistItem]
    item_count: int
    ready_count: int
    total_duration_s: float
    preparing: bool
    progress: float


class SetlistSummary(BaseModel):
    id: str
    name: str
    item_count: int
    ready_count: int
    total_duration_s: float
    preparing: bool
    updated_at: str


class SetlistCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class SetlistUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    between_songs: BetweenSongs | None = None
    gap_s: float | None = Field(default=None, ge=0, le=60)
    target_lufs: float | None = Field(default=None, ge=-30, le=-6)
    target_tp: float | None = Field(default=None, ge=-6, le=0)


class SetlistItemIn(BaseModel):
    id: str | None = None
    song_id: str
    between_override: BetweenSongs | None = None


class SetlistItems(BaseModel):
    items: list[SetlistItemIn] = Field(max_length=200)


class PrepareRequest(BaseModel):
    allow_download: bool = False


class PrepareResult(BaseModel):
    queued: int


class ExportRequest(BaseModel):
    dest_dir: str = Field(min_length=1)
    format: Literal["wav24", "wav16", "wav48", "mp3"] = "wav24"
    # Setlist items to export (default: all of them). Files keep their number in the show.
    item_ids: Annotated[list[str], Field(min_length=1)] | None = None
    # Also write every stem of stems-mode songs, in a folder per song.
    stems: bool = False
    # File names for the stems, in the user's language (defaults: English names).
    stem_labels: dict[StemName, Annotated[str, Field(min_length=1, max_length=40)]] = {}


# ---- YouTube, downloader, storage -----------------------------------------------------------


class ImportUrlRequest(BaseModel):
    url: str = Field(min_length=5, max_length=500)


class Downloader(BaseModel):
    version: str | None
    updated: bool  # a newer copy installed by "Update downloader" is in use


class Storage(BaseModel):
    library_bytes: int
    models_bytes: int
    cleanable_bytes: int


class CleanupResult(BaseModel):
    freed_bytes: int
