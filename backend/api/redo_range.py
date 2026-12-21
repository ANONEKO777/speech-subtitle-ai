"""Recognising one part of a video again (`core.redo_range`): what it would replace, the job, and
the one undo."""

from __future__ import annotations

from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StrictInt

from backend.api.deps import refused
from backend.api.jobs import JobBody, resolver_of
from backend.api.projects import jobs_of, store_of
from backend.core import redo_range, term_lists
from backend.core.jobs import Job, JobKind, OptionsError, ProjectBusy
from backend.core.notices import (
    CUES_JOB_USING,
    REDO_NO_UNDO,
    UNKNOWN_PROJECT,
    VIDEO_GONE,
    noticed,
    notices_of,
    to_json,
    unique,
)
from backend.core.pipeline import Ports, Progress, Settings, lost_record_refusal
from backend.core.projects import ProjectInfo, UnknownProject
from backend.core.source_langs import default_engine

router = APIRouter(prefix="/api/projects", tags=["redo-range"])


class RangeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_ms: StrictInt
    end_ms: StrictInt


def _info(request: Request, pid: str) -> ProjectInfo:
    try:
        return store_of(request).info(pid)
    except UnknownProject:
        said = UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)


def _length_ms(request: Request, pid: str, video: Path) -> int | None:
    """The video's length as the player saw it, else as the video file says, if known."""
    seen = store_of(request).playback(pid).duration_s or request.app.state.probe(video)
    return round(seen * 1000) if seen else None


def _plan(
    request: Request, pid: str, start_ms: int, end_ms: int
) -> tuple[ProjectInfo, redo_range.Plan]:
    """The project and what recognising the part again would replace, or the refusal the window
    shows before the person confirms."""
    info = _info(request, pid)
    if busy := jobs_of(request).active(pid):
        raise refused(409, CUES_JOB_USING(job=busy.id))
    if said := lost_record_refusal(info.folder, info.project):
        raise refused(409, said)
    video = Path(info.project.video_path)
    if not video.is_file():
        raise refused(422, VIDEO_GONE(video=str(video)))
    length = _length_ms(request, pid, video)
    try:
        made = redo_range.plan(info.project, info.folder, start_ms, end_ms, length)
    except redo_range.BadRange as exc:
        raise refused(422, notices_of(exc)[0]) from exc
    except redo_range.NotReady as exc:
        raise refused(409, notices_of(exc)[0]) from exc
    return info, made


@router.get("/{pid}/redo-range/plan")
def plan_redo(pid: str, start_ms: int, end_ms: int, request: Request) -> dict[str, Any]:
    """What recognising the part from `start_ms` to `end_ms` again would replace, for the window
    to say before the person confirms. `start_ms` and `end_ms` of the reply are the part widened
    to whole cues. Nothing is started or changed."""
    _, made = _plan(request, pid, start_ms, end_ms)
    undo = made.undo
    return {
        "start_ms": made.span.start_ms,
        "end_ms": made.span.end_ms,
        "cues_replaced": made.cues_replaced,
        "edits_replaced": made.edits_replaced,
        "languages": list(made.languages),
        "summary_exists": made.summary_exists,
        "can_undo": undo is not None,
        "undo": None
        if undo is None
        else {"start_ms": undo.start_ms, "end_ms": undo.end_ms, "made_at_ms": undo.made_at_ms},
    }


def _resolve(
    request: Request, info: ProjectInfo, target: str | None, engine: str | None
) -> tuple[Settings, Ports]:
    options = JobBody(
        engine=engine,
        source_lang=info.project.source_lang,
        keep_script=info.project.keep_script,
        target_lang=target,
    ).options()
    options = replace(options, terms=term_lists.read_choice(info.folder))
    return resolver_of(request)(options, info.folder)


def _speech(request: Request, info: ProjectInfo, target: str | None) -> tuple[Settings, Ports]:
    """The settings and engines of the speech: the engine that recognised the project when it
    can still be used, else the one a new run would take."""
    recorded = redo_range.recorded_engine(info.folder)
    default = default_engine(info.project.source_lang)
    for engine in dict.fromkeys(e for e in (recorded, default) if e):
        try:
            return _resolve(request, info, target, engine)
        except OptionsError as exc:
            if engine == default:
                raise HTTPException(422, str(exc)) from exc
    raise AssertionError("the default engine is always tried")


@router.post("/{pid}/redo-range", status_code=202)
def start_redo(pid: str, body: RangeBody, request: Request) -> dict[str, Any]:
    """Recognise the part again and translate its new cues into every finished language, with the
    settings saved now. The project stays as it is until all of it is made, and then the files it
    replaced are kept for one undo. Every language is resolved before the job starts, so a
    missing model refuses the request and nothing is written."""
    info, made = _plan(request, pid, body.start_ms, body.end_ms)
    video = Path(info.project.video_path)
    targets: list[tuple[Settings, Ports]] = []
    for code in made.languages:
        try:
            targets.append(_resolve(request, info, code, None))
        except OptionsError as exc:
            raise HTTPException(422, str(exc)) from exc
    speech = _speech(request, info, made.languages[0] if made.languages else None)
    warnings = unique(w for _, ports in (speech, *targets) for w in ports.warnings)
    job = Job(pid, warnings, kind=JobKind.REDO_RANGE)

    def work(job: Job) -> redo_range.Result:
        def progress(step: Progress, overall: float) -> None:
            job.on_progress(step, overall=overall)

        return redo_range.run(
            video,
            info.folder,
            made.span.start_ms,
            made.span.end_ms,
            speech,
            targets,
            cancel=job.cancel,
            progress=progress,
        )

    try:
        jobs_of(request).start(job, work, partial(store_of(request).folder, pid))
    except ProjectBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except UnknownProject:
        said = UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    return job.describe()


@router.post("/{pid}/redo-range/undo")
def undo_redo(pid: str, request: Request) -> dict[str, Any]:
    """Put back the subtitles the last recognised part replaced. Asking again changes nothing and
    says so with `restored: false`. It needs no model and not the video."""
    info, jobs = _info(request, pid), jobs_of(request)
    with jobs.exclusive(pid) as busy:
        if busy:
            raise refused(409, CUES_JOB_USING(job=busy))
        done = redo_range.undo(info.folder)
    if done is None:
        return {
            "restored": False,
            "start_ms": None,
            "end_ms": None,
            "notices": to_json([REDO_NO_UNDO()]),
        }
    return {"restored": True, "start_ms": done.start_ms, "end_ms": done.end_ms}
