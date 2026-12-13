"""What a player offers around the cues: the library of finished projects, where each one was left
off, thumbnails, stills, and the export of a video with the subtitle burned in."""

from __future__ import annotations

import base64
import sys
import time
from collections.abc import Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.api.deps import refused
from backend.api.projects import jobs_of, store_of
from backend.api.queue import queue_of
from backend.core import notices, recognition, render
from backend.core.audio import AudioError, probe_duration_s
from backend.core.fonts import FontMissing, burn_font, target_font
from backend.core.jobs import Job, JobKind, JobStatus
from backend.core.languages import Language, UnknownLanguage, get
from backend.core.model import Cue, Step, StepStatus
from backend.core.notices import noticed, to_json
from backend.core.playback import MAX_OFFSET_MS, Playback, with_changes
from backend.core.project_folders import THUMB
from backend.core.projects import NotReady, ProjectInfo, ProjectStore, UnknownProject
from backend.core.render import BurnBook, BurnBusy, SubtitleLook
from backend.core.source_langs import get_source
from backend.core.target_routes import Screen

router = APIRouter(prefix="/api", tags=["player"])
PICKED_FOLDERS = "output-folders.txt"


class PlaybackBody(BaseModel):
    """Only the fields sent change."""

    model_config = ConfigDict(extra="forbid")
    position_s: float | None = Field(default=None, ge=0, le=1e7)
    duration_s: float | None = Field(default=None, ge=0, le=1e7)
    offset_ms: int | None = Field(default=None, ge=-MAX_OFFSET_MS, le=MAX_OFFSET_MS)
    opened: bool = False
    dismiss_recognition: bool = False
    """Dismiss the notice about older speech recognition, until the revision rises again."""


class Look(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["en", "zh", "both"] = "both"
    zh_first: bool = True
    size_ratio: float = Field(default=0.045, ge=0.01, le=0.2)
    color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")

    def look(self) -> SubtitleLook:
        return SubtitleLook(self.mode, self.zh_first, self.size_ratio, self.color)


class StillBody(Look):
    time_s: float = Field(ge=0, le=1e7)
    lang: str | None = None
    burn: bool = False
    dir: str | None = None


class BurnBody(Look):
    """The part from `start_s` to `end_s` seconds, or to the end of the video when `end_s` is
    None."""

    lang: str | None = None
    start_s: float = Field(default=0, ge=0, le=1e7)
    end_s: float | None = Field(default=None, gt=0, le=1e7)
    dir: str | None = None


def _burns(request: Request) -> BurnBook:
    return request.app.state.burns


def _known(request: Request, pid: str) -> tuple[ProjectStore, Path]:
    store = store_of(request)
    try:
        return store, Path(store.info(pid).project.video_path)
    except UnknownProject:
        said = notices.UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)


def _playback_json(state: Playback) -> dict[str, Any]:
    return {
        "position_s": state.position_s,
        "duration_s": state.duration_s,
        "offset_ms": state.offset_ms,
        "opened_at_ms": state.opened_at_ms,
    }


def picked_folders(user_data: Path) -> list[Path]:
    """The folders the person chose in the native dialog, which only the desktop shell writes."""
    try:
        lines = (user_data / PICKED_FOLDERS).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [Path(line) for line in lines if line.strip()]


def _inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _out_dir(request: Request, given: str | None, leaf: str) -> Path:
    """The folder the person chose in the native dialog, else a folder under the app data, made
    when missing. A request cannot name any other folder."""
    user_data: Path = request.app.state.user_data
    if not given:
        folder = user_data / leaf
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            said = notices.PLAYER_FOLDER_UNUSABLE(folder=str(folder), error=str(exc))
            raise HTTPException(422, said.message) from noticed(ValueError, said)
        return folder
    folder = Path(given)
    if not folder.is_absolute():
        raise refused(422, notices.PLAYER_DIR_NOT_ABSOLUTE(path=given))
    try:
        real = folder.resolve(strict=True)
        allowed = [
            (user_data / "screenshots").resolve(),
            (user_data / "exports").resolve(),
            *(p.resolve() for p in picked_folders(user_data)),
        ]
    except OSError as exc:
        said = notices.PLAYER_FOLDER_UNUSABLE(folder=str(folder), error=str(exc))
        raise HTTPException(422, said.message) from noticed(ValueError, said)
    if not real.is_dir() or not any(_inside(real, root) for root in allowed):
        raise refused(422, notices.PLAYER_NOT_PICKED(folder=str(folder)))
    return real


_NAME_LIMIT = 255
_WINDOWS_PATH_LIMIT = 259
"""What a whole path may be on a Windows with long paths off, as it is installed."""
_NUMBER_ROOM = len("-999")
_SHORTEST_STEM = 16


def _as_counted(text: str) -> int:
    """The length of `text` as the file system counts it: UTF-16 units on Windows, else bytes."""
    if sys.platform == "win32":
        return len(text.encode("utf-16-le")) // 2
    return len(text.encode("utf-8"))


def _fitting(folder: Path, stem: str, ending: str) -> str:
    """`stem`, cut at its end until `<stem><ending>` can be a file in `folder`, with room for the
    number that a second file of that name gets."""
    taken = _as_counted(ending) + _NUMBER_ROOM
    room = _NAME_LIMIT - taken
    if sys.platform == "win32":
        in_path = _WINDOWS_PATH_LIMIT - _as_counted(f"{folder}\\") - taken
        room = min(room, max(in_path, _SHORTEST_STEM))
    while _as_counted(stem) > room:
        stem = stem[:-1]
    return stem


def _free(folder: Path, video_stem: str, tail: str, suffix: str) -> Path:
    """A name in `folder` that no file has: the video's, then `tail`, then `suffix`."""
    stem = _fitting(folder, video_stem, tail + suffix) + tail
    path = folder / f"{stem}{suffix}"
    n = 2
    while path.exists():
        path = folder / f"{stem}-{n}{suffix}"
        n += 1
    return path


def _video(path: Path) -> Path:
    if not path.is_file():
        raise refused(409, notices.PLAYER_VIDEO_GONE(path=str(path)))
    return path


def _cues(store: ProjectStore, pid: str, lang: str | None) -> tuple[str, list[Any]]:
    try:
        code = get(lang or store.active_lang(pid)).code
        return code, store.cues(pid, code)
    except (NotReady, UnknownLanguage) as exc:
        raise HTTPException(409, str(exc)) from exc


def _unfinished(info: ProjectInfo) -> tuple[int, dict[str, Any]] | None:
    """A project that was worked on and has no translation: when it was last worked on, and how
    the list shows it. None for one that no step ever ran on."""
    project = info.project
    states = project.steps
    if all(s.status is StepStatus.PENDING and s.key is None for s in states.values()):
        return None
    stopped = next(step for step in Step if states[step].status is not StepStatus.DONE)
    video = Path(project.video_path)
    return max(s.updated_at_ms or 0 for s in states.values()), {
        "id": info.id,
        "video_path": str(video),
        "title": video.stem,
        "exists": video.is_file(),
        "source_lang": project.source_lang,
        "target_lang": project.active_lang,
        "step": stopped.value,
    }


@router.get("/projects")
def list_projects(request: Request) -> dict[str, Any]:
    """`projects`: every project with a finished translation, most recently opened first.
    `unfinished`: every other one that a run started on, most recently worked on first, except
    those the batch still holds, which it shows itself.
    `unreadable`, only when there are any: the projects whose record cannot be used.

    `rerun_job` is the job running recognition again on a project, so that a window that has
    reloaded can follow it again. `running`, only when there is one, is the video of another
    job outside the batch, for the same reason: the one that runs, else one that waits."""
    store, jobs = store_of(request), jobs_of(request)
    held = queue_of(request).held_projects()
    items: list[dict[str, Any]] = []
    unfinished: list[tuple[int, dict[str, Any]]] = []
    unreadable: list[dict[str, Any]] = []
    running: str | None = None
    followed: Job | None = None
    for pid in store.ids():
        try:
            job = jobs.active(pid)
            if job and job.kind in (JobKind.RUN, JobKind.SUMMARY) and pid not in held:
                if followed is None or job.status is JobStatus.RUNNING:
                    followed, running = job, str(Path(store.info(pid).project.video_path))
            langs = store.translated_langs(pid)
            if not langs:
                found = None if pid in held else _unfinished(store.info(pid))
                if found is not None:
                    unfinished.append(found)
                continue
            state = store.playback(pid)
            project = store.info(pid).project
            video = Path(project.video_path)
            items.append(
                {
                    "id": pid,
                    "video_path": str(video),
                    "title": video.stem,
                    "exists": video.is_file(),
                    "langs": langs,
                    "source_lang": project.source_lang,
                    "older_recognition": recognition.notice_due(
                        project.recognition, state.recognition_dismissed
                    ),
                    "duration_s": store.length_s(pid),
                    "position_s": state.position_s,
                    "opened_at_ms": state.opened_at_ms,
                    "rerun_job": job.id if job and job.kind is JobKind.RERECOGNIZE else None,
                }
            )
        except UnknownProject:
            if (shown := _unreadable(store, pid)) is not None:
                unreadable.append(shown)
        except OSError:
            continue
    items.sort(key=lambda i: (-i["opened_at_ms"], i["title"]))
    unfinished.sort(key=lambda found: (-found[0], found[1]["title"]))
    reply: dict[str, Any] = {"projects": items, "unfinished": [shown for _, shown in unfinished]}
    if running is not None:
        reply["running"] = running
    if unreadable:
        reply["unreadable"] = sorted(unreadable, key=lambda i: i["id"])
    return reply


def _unreadable(store: ProjectStore, pid: str) -> dict[str, Any] | None:
    """How the list shows a project whose record cannot be used, so that it can still be deleted.
    None when there is no record."""
    try:
        store.folder(pid)
    except UnknownProject:
        return None
    video = store.recorded_video(pid)
    return {"id": pid, "video_path": video, "title": Path(video).stem if video else pid}


@router.get("/projects/{pid}/playback")
def get_playback(pid: str, request: Request) -> dict[str, Any]:
    store, _ = _known(request, pid)
    return _playback_json(store.playback(pid))


@router.put("/projects/{pid}/playback")
def put_playback(pid: str, body: PlaybackBody, request: Request) -> dict[str, Any]:
    store, _ = _known(request, pid)
    sent = body.model_dump(exclude={"opened", "dismiss_recognition"})
    changes: dict[str, float | int] = {k: v for k, v in sent.items() if v is not None}
    if body.opened:
        changes["opened_at_ms"] = time.time_ns() // 1_000_000
    if body.dismiss_recognition:
        changes["recognition_dismissed"] = recognition.REVISION
    try:
        state = with_changes(store.playback(pid), **changes)
        store.save_playback(pid, state)
    except UnknownProject:
        said = notices.UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    return _playback_json(state)


@router.get("/projects/{pid}/media")
def get_media(pid: str, request: Request) -> dict[str, Any]:
    """What the player needs to know about the media: `frame_rate`, null when unknown, and
    `size_bytes`, the size of the file, which an export's size is guessed from."""
    _, video = _known(request, pid)
    found = _video(video)
    return {"frame_rate": render.frame_rate(found), "size_bytes": found.stat().st_size}


@router.get("/projects/{pid}/thumbnail")
def get_thumbnail(pid: str, request: Request) -> Response:
    store, video = _known(request, pid)
    cached = store.folder(pid) / THUMB
    if cached.is_file():
        return _picture(cached.read_bytes())
    at = min(max(store.length_s(pid) * 0.1, 1.0), 60.0)
    # Made outside the project folder: a deletion must not meet a file that ffmpeg has open.
    with TemporaryDirectory(prefix="vst-thumb-", ignore_cleanup_errors=True) as work:
        made = Path(work) / THUMB
        try:
            render.thumbnail(_video(video), at, made)
        except AudioError as exc:
            raise HTTPException(500, str(exc)) from exc
        picture = made.read_bytes()
    try:
        store.save_thumbnail(pid, picture)
    except UnknownProject:
        said = notices.UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    return _picture(picture)


def _picture(jpeg: bytes) -> Response:
    return Response(jpeg, media_type="image/jpeg", headers={"cache-control": "max-age=86400"})


@router.post("/projects/{pid}/screenshot")
def take_still(pid: str, body: StillBody, request: Request) -> dict[str, Any]:
    """Save the frame at `time_s` as a PNG, with the subtitle burned in when `burn` is set, and
    return it too so the app can put it on the clipboard."""
    store, video = _known(request, pid)
    burn = None
    if body.burn:
        code, cues = _cues(store, pid, body.lang)
        look = _look(body, cues, get(code), _screen(store, pid, get(code)))
        burn = (cues, get(code).wrap, look, store.playback(pid).offset_ms)
    folder = _out_dir(request, body.dir, "screenshots")
    out = _free(folder, video.stem, f"_{_stamp(body.time_s)}{'_sub' if burn else ''}", ".png")
    try:
        render.still(_video(video), body.time_s, out, burn=burn)
    except AudioError as exc:
        raise HTTPException(500, str(exc)) from exc
    return {"path": str(out), "png_base64": base64.b64encode(out.read_bytes()).decode("ascii")}


def _stamp(t: float) -> str:
    """A time for a file name, `hh-mm-ss.mmm`."""
    return f"{int(t // 3600):02d}-{int(t // 60 % 60):02d}-{t % 60:06.3f}"


def _screen(store: ProjectStore, pid: str, lang: Language) -> Screen | None:
    return get_source(store.info(pid).project.source_lang).toward(lang).screen


def _look(
    body: StillBody | BurnBody, cues: Sequence[Cue], lang: Language, screen: Screen | None = None
) -> SubtitleLook:
    """The look of the burned subtitle, with a font that draws the spoken language's text. A PC
    with no such font is a 422 that says so, before any video is encoded."""
    try:
        return replace(
            body.look(),
            source_font=burn_font(cues),
            target_font=target_font(cues, lang, wanted=screen.fonts if screen else ()),
            screen=screen,
        )
    except FontMissing as exc:
        raise HTTPException(422, str(exc)) from exc


def _burn_json(job: render.BurnJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "state": job.state,
        "percent": round(job.percent, 1),
        "output": str(job.output),
        "error": job.error,
        "error_notices": to_json(job.error_notices),
    }


@router.post("/projects/{pid}/burn", status_code=202)
def start_burn(pid: str, body: BurnBody, request: Request) -> dict[str, Any]:
    store, video = _known(request, pid)
    code, cues = _cues(store, pid, body.lang)
    source = _video(video)
    total = probe_duration_s(source) or store.length_s(pid)
    try:
        part = render.part_of(total, body.start_s, body.end_s)
    except render.BadPart as exc:
        raise HTTPException(422, str(exc)) from exc
    folder = _out_dir(request, body.dir, "exports")
    shown = "" if body.end_s is None else f".{_stamp(part.start_s)}_{_stamp(part.end_s)}"
    out = _free(folder, video.stem, f"{shown}.{code}.burned", ".mp4")
    try:
        job = _burns(request).start(
            source,
            out,
            cues=cues,
            wrap=get(code).wrap,
            look=_look(body, cues, get(code), _screen(store, pid, get(code))),
            offset_ms=store.playback(pid).offset_ms,
            part=part,
            project_id=pid,
            admit=partial(store.folder, pid),
        )
    except BurnBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except UnknownProject:
        said = notices.UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    return _burn_json(job)


@router.get("/burns/{job_id}")
def get_burn(job_id: str, request: Request) -> dict[str, Any]:
    job = _burns(request).get(job_id)
    if job is None:
        raise refused(404, notices.UNKNOWN_EXPORT(id=repr(job_id)))
    return _burn_json(job)


@router.post("/burns/{job_id}/cancel")
def cancel_burn(job_id: str, request: Request) -> dict[str, Any]:
    if not _burns(request).cancel(job_id):
        raise refused(404, notices.UNKNOWN_EXPORT(id=repr(job_id)))
    return {"ok": True}
