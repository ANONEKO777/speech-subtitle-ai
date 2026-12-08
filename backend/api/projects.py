from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.api.deps import refused
from backend.core import cue_failures, notices, recognition, rerecognize
from backend.core.cue_edits import CueProblem
from backend.core.jobs import Job, JobBook
from backend.core.languages import UnknownLanguage
from backend.core.languages import get as get_language
from backend.core.media import accepted_extensions, is_media
from backend.core.model import Cue, Step, StepState
from backend.core.notices import UNKNOWN_PROJECT, noticed
from backend.core.playback import read_playback
from backend.core.projects import (
    MEDIA_TYPES,
    BadCues,
    NotReady,
    ProjectInfo,
    ProjectStore,
    SubFormat,
    UnknownProject,
    UnreadableProject,
)
from backend.core.subtitle_io import RenderLang
from backend.core.summarize import Lang

router = APIRouter(prefix="/api/projects", tags=["projects"])


class NewProject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    video_path: str = Field(min_length=1)


class CueBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(ge=0)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    en: str
    zh: str


class CuesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cues: list[CueBody]


def store_of(request: Request) -> ProjectStore:
    return request.app.state.projects


def jobs_of(request: Request) -> JobBook:
    return request.app.state.jobs


def _steps_json(steps: Mapping[Step, StepState]) -> dict[str, Any]:
    return {
        step.value: {
            "status": state.status.value,
            "updated_at_ms": state.updated_at_ms,
            "error": state.error,
            "degraded": state.degraded,
        }
        for step, state in steps.items()
    }


def _failed_cues_json(info: ProjectInfo) -> dict[str, Any]:
    """The cues each language's translation could not do, for the languages that have any:
    `failed` ids, and `english` for the ones that show their English."""
    found = {
        code: cue_failures.read(info.folder, get_language(code))
        for code in info.project.languages()
    }
    return {
        code: {"failed": list(f.failed), "english": list(f.english)}
        for code, f in found.items()
        if f
    }


def _recognition_json(info: ProjectInfo) -> dict[str, Any]:
    """`revision` made the project's words and `current` is what a run would use now. The notice
    about `older` words is due while `dismissed` is below `current`."""
    revision = info.project.recognition
    return {
        "revision": revision,
        "current": recognition.REVISION,
        "older": recognition.is_older(revision),
        "dismissed": read_playback(info.folder).recognition_dismissed,
    }


def _previous_json(info: ProjectInfo) -> dict[str, Any] | None:
    """The backup that running recognition again left."""
    backup = rerecognize.previous(info.folder)
    return None if backup is None else asdict(backup)


def _rerun_json(info: ProjectInfo, busy: bool) -> dict[str, Any] | None:
    """A rerun of recognition that did not end in a swap. None while a job is on the project."""
    left = None if busy else rerecognize.pending(info.folder)
    return None if left is None else asdict(left)


def _job_languages_json(job: Job | None) -> dict[str, str]:
    """The languages a running or waiting run takes. The project records them once it starts."""
    if job is None or job.languages is None:
        return {}
    source, target = job.languages
    return {"active_job_source": source, "active_job_target": target}


def project_json(info: ProjectInfo, jobs: JobBook) -> dict[str, Any]:
    """`steps` is every step as it stands for `active_lang`, the language last worked on.
    `languages` has the translate, export and summarize steps of every language the project
    has been given, and `failed_cues` the cues of a translation that has none."""
    active = jobs.active(info.id)
    return {
        "id": info.id,
        "video_path": info.project.video_path,
        "folder": str(info.folder),
        "active_lang": info.project.active_lang,
        "source_lang": info.project.source_lang,
        "keep_script": info.project.keep_script,
        "steps": _steps_json(info.project.steps),
        "languages": {
            lang: _steps_json(states) for lang, states in info.project.languages().items()
        },
        "files": {name: str(path) for name, path in info.files.items()},
        "active_job": active.id if active else None,
        "active_job_kind": active.kind.value if active else None,
        **_job_languages_json(active),
        "previous": _previous_json(info),
        "rerun": _rerun_json(info, active is not None),
        "failed_cues": _failed_cues_json(info),
        "recognition": _recognition_json(info),
    }


def _known(store: ProjectStore, pid: str) -> ProjectInfo:
    try:
        return store.info(pid)
    except UnknownProject:
        said = UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)


def _bad_cues(message: str, problems: Sequence[CueProblem]) -> HTTPException:
    """422 whose detail names each cue at fault, so the editor can show the error on it."""
    found = [{"id": p.id, "code": p.code, "message": p.message, "other": p.other} for p in problems]
    return HTTPException(422, {"message": message, "problems": found})


@router.post("")
def create_project(body: NewProject, request: Request, response: Response) -> dict[str, Any]:
    video = Path(body.video_path)
    if not video.is_absolute() or not video.is_file():
        raise refused(422, notices.PROJECT_NOT_A_FILE(path=str(video)))
    if not is_media(video):
        said = notices.PROJECT_NOT_MEDIA(
            extension=video.suffix or video.name, accepted=accepted_extensions()
        )
        raise refused(422, said)
    try:
        info, created = store_of(request).create(video)
    except UnreadableProject as exc:
        raise HTTPException(409, str(exc)) from exc
    response.status_code = 201 if created else 200
    return project_json(info, jobs_of(request))


@router.get("/{pid}")
def get_project(pid: str, request: Request) -> dict[str, Any]:
    return project_json(_known(store_of(request), pid), jobs_of(request))


@router.get("/{pid}/subtitles")
def get_subtitles(
    pid: str,
    request: Request,
    lang: Annotated[RenderLang, Query()] = "bilingual",
    format: Annotated[SubFormat, Query()] = "srt",
    target_lang: Annotated[str | None, Query()] = None,
) -> Response:
    """`lang` picks the texts to show and `target_lang` the translation they come from, by
    default the language the project was last worked on."""
    store = store_of(request)
    _known(store, pid)
    try:
        text = store.subtitles(pid, lang, format, target_lang)
    except NotReady as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(text.encode("utf-8"), media_type=f"{MEDIA_TYPES[format]}; charset=utf-8")


class PutBackBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    made_at_ms: int
    """`previous.made_at_ms` of the project as the caller saw it."""


@router.post("/{pid}/previous/restore")
def restore_previous(pid: str, body: PutBackBody, request: Request) -> dict[str, Any]:
    """Put back the subtitles that running recognition again replaced, and keep the ones they
    replace as the backup. It needs no model and not the video."""
    store, jobs = store_of(request), jobs_of(request)
    info = _known(store, pid)
    with jobs.exclusive(pid) as busy:
        if busy:
            raise refused(409, notices.CUES_JOB_USING(job=busy))
        try:
            rerecognize.put_back(info.folder, body.made_at_ms)
        except rerecognize.NoBackup as exc:
            raise HTTPException(404, str(exc)) from exc
        except rerecognize.BackupChanged as exc:
            raise HTTPException(409, str(exc)) from exc
    return project_json(store.info(pid), jobs)


@router.put("/{pid}/subtitles")
def put_subtitles(
    pid: str,
    body: CuesBody,
    request: Request,
    target_lang: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    store, jobs = store_of(request), jobs_of(request)
    _known(store, pid)
    cues: list[Cue] = []
    problems: list[CueProblem] = []
    for c in body.cues:
        try:
            cues.append(Cue(c.id, c.start_ms, c.end_ms, c.en, c.zh))
        except ValueError as exc:
            code = "end_before_start" if c.end_ms < c.start_ms else "bad_text"
            problems.append(CueProblem(c.id, code, str(exc)))
    if problems:
        raise _bad_cues("some cues are not valid", problems)
    with jobs.exclusive(pid) as busy:
        if busy:
            raise refused(409, notices.CUES_JOB_USING(job=busy))
        # A deletion holds the same thing, so one that came first is seen here.
        _known(store, pid)
        try:
            store.save_cues(pid, cues, target_lang)
        except NotReady as exc:
            raise HTTPException(409, str(exc)) from exc
        except BadCues as exc:
            raise _bad_cues(str(exc), exc.problems) from exc
        except UnknownLanguage as exc:
            raise HTTPException(422, str(exc)) from exc
    return project_json(_known(store, pid), jobs)


@router.get("/{pid}/edits")
def get_edits(
    pid: str, request: Request, target_lang: Annotated[str | None, Query()] = None
) -> dict[str, Any]:
    """The ids of the cues a person corrected. A rerun of translate keeps them."""
    store = store_of(request)
    _known(store, pid)
    try:
        return {"ids": store.edited_ids(pid, target_lang)}
    except UnknownLanguage as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{pid}/summary")
def get_summary(
    pid: str, request: Request, lang: Annotated[Lang | None, Query()] = None
) -> Response:
    """`lang` is a language code or `en`. The default is the language last worked on."""
    store = store_of(request)
    _known(store, pid)
    try:
        content = store.summary(pid, lang)
    except NotReady as exc:
        raise HTTPException(409, str(exc)) from exc
    except UnknownLanguage as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(content, media_type="text/markdown; charset=utf-8")
