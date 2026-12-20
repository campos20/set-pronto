from __future__ import annotations

import mimetypes
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, StreamingResponse

from ..core.errors import NotFound
from ..jobs import repo as jobs_repo
from ..library.service import Services
from ..setlists import repo as setlists_repo
from ..setlists.service import SetlistService
from . import schemas

router = APIRouter()

AUDIO_TYPES = {
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".aif": "audio/aiff",
    ".aiff": "audio/aiff",
}


def svc(request: Request) -> Services:
    return request.app.state.services


def setlists(request: Request) -> SetlistService:
    return SetlistService(svc(request))


# ---- songs -----------------------------------------------------------------------------------


@router.get("/songs", response_model=list[schemas.Song])
def list_songs(request: Request):
    return svc(request).list_songs()


@router.get("/songs/{song_id}", response_model=schemas.Song)
def get_song(song_id: str, request: Request):
    return svc(request).get_song(song_id)


@router.patch("/songs/{song_id}", response_model=schemas.Song)
def update_song(song_id: str, body: schemas.SongUpdate, request: Request):
    return svc(request).update_song(song_id, body.model_dump(exclude_unset=True))


@router.delete("/songs/{song_id}", status_code=204)
def delete_song(song_id: str, request: Request):
    svc(request).delete_song(song_id)


@router.post("/songs/import", response_model=schemas.ImportResult)
def import_songs(body: schemas.ImportRequest, request: Request):
    return svc(request).import_files(body.paths)


@router.post(
    "/songs/import-url",
    response_model=schemas.JobRef,
    responses={400: {"model": schemas.ErrorBody}},
)
def import_url(body: schemas.ImportUrlRequest, request: Request):
    """Download a song from a YouTube link (the UI shows the rights notice first)."""
    return {"job_id": svc(request).import_url(body.url)}


@router.post(
    "/songs/{song_id}/separate",
    response_model=schemas.SeparationRequestResult,
    responses={409: {"model": schemas.ErrorBody}},
)
def separate(song_id: str, body: schemas.SeparationRequest, request: Request):
    return svc(request).request_separation(song_id, body.allow_download)


@router.post(
    "/songs/{song_id}/save-original",
    response_model=schemas.SavedFile,
    responses={400: {"model": schemas.ErrorBody}, 404: {"model": schemas.ErrorBody}},
)
def save_original(song_id: str, body: schemas.SaveOriginalRequest, request: Request):
    """Copy the imported or downloaded file, untouched, to a file the user chose."""
    return {"path": str(svc(request).save_original(song_id, body.dest_path))}


@router.post(
    "/songs/{song_id}/leadsheet",
    response_model=schemas.LeadSheetRequestResult,
    responses={400: {"model": schemas.ErrorBody}, 409: {"model": schemas.ErrorBody}},
)
def leadsheet(song_id: str, body: schemas.LeadSheetRequest, request: Request):
    """Write a lead sheet (MusicXML: chords, bars, key, sections) to a file the user chose."""
    return svc(request).request_leadsheet(
        song_id, body.dest_path, body.allow_download, body.time_signature
    )


@router.post(
    "/songs/{song_id}/render",
    response_model=schemas.RenderRequestResult,
    responses={409: {"model": schemas.ErrorBody}},
)
def render(song_id: str, body: schemas.RenderRequest, request: Request):
    return svc(request).request_render(song_id, body.target)


@router.get("/songs/{song_id}/beats", response_model=schemas.Beats)
def beats(song_id: str, request: Request):
    return svc(request).beats(song_id)


@router.get("/songs/{song_id}/info", response_model=schemas.SongInfo)
def song_info(song_id: str, request: Request):
    return svc(request).song_info(song_id)


@router.get("/songs/{song_id}/preview")
def preview(
    song_id: str,
    request: Request,
    start_s: Annotated[float, Query(ge=0)] = 0,
    duration_s: Annotated[float, Query(gt=0, le=60)] = 20,
    pitch: Annotated[float, Query(ge=-12, le=12)] = 0,
    tempo: Annotated[float, Query(ge=0.5, le=1.5)] = 1,
    formants: bool = True,
    original: bool = False,
):
    """Short excerpt with pitch/tempo applied (same engine as the render) to listen first.

    `original`: from the original recording whatever the song's separation mode (practice mode)."""
    path = svc(request).preview(song_id, start_s, duration_s, pitch, tempo, formants, original)
    return FileResponse(path, media_type="audio/wav")


@router.get("/songs/{song_id}/audio")
def song_audio(song_id: str, request: Request, stem: Annotated[schemas.Stem, Query()] = "original"):
    path = svc(request).stem_path(song_id, stem)
    if not path.is_file():
        raise NotFound("file_not_found")
    media = AUDIO_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0]
    return FileResponse(path, media_type=media or "application/octet-stream")


@router.get("/songs/{song_id}/peaks")
def song_peaks(song_id: str, request: Request, stem: Annotated[schemas.Stem, Query()] = "original"):
    path = svc(request).peaks_path(song_id, stem)
    if not path.is_file():
        raise NotFound("peaks_not_ready")
    return FileResponse(path, media_type="application/json")


# ---- setlists --------------------------------------------------------------------------------


@router.get("/setlists", response_model=list[schemas.SetlistSummary])
def list_setlists(request: Request):
    return setlists(request).summaries()


@router.post("/setlists", response_model=schemas.Setlist)
def create_setlist(body: schemas.SetlistCreate, request: Request):
    sid = setlists_repo.create(svc(request).db.conn(), body.name)
    return setlists(request).view(sid)


@router.get("/setlists/{setlist_id}", response_model=schemas.Setlist)
def get_setlist(setlist_id: str, request: Request):
    return setlists(request).view(setlist_id)


@router.patch("/setlists/{setlist_id}", response_model=schemas.Setlist)
def update_setlist(setlist_id: str, body: schemas.SetlistUpdate, request: Request):
    setlists_repo.update(svc(request).db.conn(), setlist_id, body.model_dump(exclude_unset=True))
    return setlists(request).view(setlist_id)


@router.delete("/setlists/{setlist_id}", status_code=204)
def delete_setlist(setlist_id: str, request: Request):
    setlists_repo.delete(svc(request).db.conn(), setlist_id)


@router.post("/setlists/{setlist_id}/duplicate", response_model=schemas.Setlist)
def duplicate_setlist(setlist_id: str, body: schemas.SetlistCreate, request: Request):
    new_id = setlists_repo.duplicate(svc(request).db.conn(), setlist_id, body.name)
    return setlists(request).view(new_id)


@router.put("/setlists/{setlist_id}/items", response_model=schemas.Setlist)
def set_setlist_items(setlist_id: str, body: schemas.SetlistItems, request: Request):
    setlists_repo.replace_items(
        svc(request).db.conn(), setlist_id, [i.model_dump() for i in body.items]
    )
    return setlists(request).view(setlist_id)


@router.post(
    "/setlists/{setlist_id}/prepare",
    response_model=schemas.PrepareResult,
    responses={409: {"model": schemas.ErrorBody}},
)
def prepare_setlist(setlist_id: str, body: schemas.PrepareRequest, request: Request):
    return setlists(request).prepare(setlist_id, body.allow_download)


@router.post(
    "/setlists/{setlist_id}/export",
    response_model=schemas.JobRef,
    responses={409: {"model": schemas.ErrorBody}},
)
def export_setlist(setlist_id: str, body: schemas.ExportRequest, request: Request):
    return setlists(request).export(
        setlist_id,
        body.dest_dir,
        body.format,
        body.stems,
        dict(body.stem_labels),
        body.item_ids,
    )


@router.get("/setlists/{setlist_id}/items/{item_id}/audio")
def setlist_item_audio(
    setlist_id: str,
    item_id: str,
    request: Request,
    stem: Annotated[schemas.StemName | None, Query()] = None,
):
    """The prepared song, or with `stem` one of its stems (stems mode) for the show mixer."""
    path = setlists(request).item_audio(setlist_id, item_id, stem)
    return FileResponse(path, media_type="audio/wav")


# ---- system: downloader and storage ------------------------------------------------------------


@router.get("/system/downloader", response_model=schemas.Downloader)
def downloader(request: Request):
    from ..youtube.download import downloader_version, updated_downloader_file

    paths = svc(request).paths
    return {
        "version": downloader_version(paths),
        "updated": updated_downloader_file(paths).is_file(),
    }


@router.post("/system/downloader/update", response_model=schemas.JobRef)
def update_downloader(request: Request):
    s = svc(request)
    active = jobs_repo.find_jobs(s.db.conn(), "update_downloader", ("queued", "running"))
    if active:
        return {"job_id": active[0]["id"]}
    job_id = jobs_repo.create_job(s.db.conn(), "update_downloader", {"label": "yt-dlp"})
    s.scheduler.wake()
    return {"job_id": job_id}


@router.get("/system/storage", response_model=schemas.Storage)
def storage(request: Request):
    from ..library.cleanup import make_plan, storage_usage

    s = svc(request)
    return {**storage_usage(s), "cleanable_bytes": make_plan(s).bytes}


@router.post(
    "/system/cleanup",
    response_model=schemas.CleanupResult,
    responses={409: {"model": schemas.ErrorBody}},
)
def cleanup(request: Request):
    from ..library.cleanup import run_cleanup

    return run_cleanup(svc(request))


# ---- models ----------------------------------------------------------------------------------


@router.get("/models", response_model=list[schemas.Model])
def list_models(request: Request):
    return svc(request).list_models()


@router.post("/models/{model_id}/download", response_model=schemas.JobRef)
def download_model(model_id: str, request: Request):
    return {"job_id": svc(request).download_model(model_id)}


@router.delete("/models/{model_id}", status_code=204, responses={409: {"model": schemas.ErrorBody}})
def delete_model(model_id: str, request: Request):
    svc(request).delete_model(model_id)


# ---- jobs ------------------------------------------------------------------------------------


@router.get("/jobs", response_model=list[schemas.Job])
def list_jobs(request: Request):
    return jobs_repo.list_jobs(svc(request).db.conn())


@router.post("/jobs/{job_id}/cancel", status_code=204)
def cancel_job(job_id: str, request: Request):
    svc(request).scheduler.cancel(job_id)


@router.post("/jobs/{job_id}/retry", status_code=204)
def retry_job(job_id: str, request: Request):
    svc(request).scheduler.retry(job_id)


@router.get("/events")
def events(request: Request):
    """Server-sent events: {"type": "job" | "job_progress" | "library_changed", ...}."""
    return StreamingResponse(
        request.app.state.broker.stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
