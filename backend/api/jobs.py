from __future__ import annotations

import json
import secrets
import shutil
from collections.abc import AsyncIterator
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from backend.api.deps import refused
from backend.api.projects import jobs_of, store_of
from backend.core import rerecognize, retranslate, term_fix, term_lists
from backend.core.jobs import (
    EventLog,
    Job,
    JobEvent,
    JobKind,
    JobOptions,
    OptionsError,
    ProjectBusy,
    Resolver,
)
from backend.core.languages import UnknownLanguage
from backend.core.languages import get as get_language
from backend.core.model import DEFAULT_SOURCE, Step, StepStatus
from backend.core.notices import (
    CUES_NO_TRANSLATION,
    CUES_WRONG_IDS,
    RERUN_NO_SPACE,
    UNKNOWN_PROJECT,
    VIDEO_GONE,
    noticed,
    unique,
)
from backend.core.pipeline import Ports, Progress, Settings, lost_record_refusal, source_refusal
from backend.core.project_folders import Folders
from backend.core.projects import ProjectInfo, UnknownProject
from backend.core.source_langs import default_engine, default_target, get_source
from backend.core.summarize import ENGLISH_SUMMARY_FILE
from backend.core.term_lists import TermChoice
from backend.core.translate import BATCH_SIZE
from backend.manager.profiles import QWEN3_8B

router = APIRouter(prefix="/api", tags=["jobs"])


class TermChoiceBody(BaseModel):
    """The term lists a translation uses, in order, and for a term two of them translate
    differently, the id of the list the person picked (`term_lists.TermChoice`)."""

    model_config = ConfigDict(extra="forbid")
    lists: list[str] = Field(default=[], max_length=200)
    prefer: dict[str, str] = {}

    def choice(self) -> TermChoice:
        return TermChoice.parse(self.model_dump())


class JobBody(BaseModel):
    """What a client may choose. The pipeline's steps all run, and the ones whose inputs did not
    change are skipped, so there is no list of steps to pick (`ProjectJobBody` has the one
    exception)."""

    model_config = ConfigDict(extra="forbid")
    engine: str | None = None
    """None is the source's own default."""
    llm: str = QWEN3_8B
    llm_model: str | None = None
    cpu: bool = False
    term_lists: TermChoiceBody | None = None
    """None keeps the lists the project's last translation used."""
    summary_en: bool = False
    batch_size: int = Field(default=BATCH_SIZE, ge=1, le=4 * BATCH_SIZE)
    target_lang: str | None = None
    """None is the source's own default."""
    source_lang: str = DEFAULT_SOURCE
    keep_script: bool = False
    """Leave the characters of a Chinese talk as the recogniser wrote them."""

    @field_validator("target_lang")
    @classmethod
    def _known_language(cls, code: str | None) -> str | None:
        return None if code is None else get_language(code).code

    @field_validator("source_lang")
    @classmethod
    def _known_source(cls, code: str) -> str:
        return get_source(code).code

    @model_validator(mode="after")
    def _source_has_target(self) -> JobBody:
        if isinstance(self, ProjectJobBody) and self.summary_only:
            return self
        source = get_source(self.source_lang)
        if not source.supports(get_language(self.target)):
            raise ValueError(
                f"{source.name} speech can be translated into {source.allowed_targets()}, "
                f"not {self.target}"
            )
        return self

    @property
    def target(self) -> str:
        return self.target_lang or default_target(self.source_lang)

    def options(self) -> JobOptions:
        return JobOptions(
            self.engine or default_engine(self.source_lang),
            self.llm,
            self.llm_model,
            self.cpu,
            self.summary_en,
            self.batch_size,
            self.target,
            self.source_lang,
            self.keep_script,
            None if self.term_lists is None else self.term_lists.choice(),
        )


class ProjectJobBody(JobBody):
    summary_only: bool = False
    """Make the summary of `target_lang` over the subtitles the project has, for a run that ended
    before it. No other step runs, so a translation, and what a person corrected in it, is never
    made again for it. The video's own language is used, whatever `source_lang` says."""


class RerunBody(BaseModel):
    """What a rerun of speech recognition may change. `rerecognize.plan` says what None means."""

    model_config = ConfigDict(extra="forbid")
    source_lang: str | None = None
    keep_script: bool | None = None

    @field_validator("source_lang")
    @classmethod
    def _known_source(cls, code: str | None) -> str | None:
        return None if code is None else get_source(code).code


class RetranslateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_lang: str
    ids: list[StrictInt] = Field(min_length=1, max_length=100_000)


def resolver_of(request: Request) -> Resolver:
    return request.app.state.resolver


def _job(request: Request, job_id: str) -> Job:
    job = jobs_of(request).get(job_id)
    if job is None:
        raise HTTPException(404, f"unknown job {job_id!r}")
    return job


@router.post("/projects/{pid}/jobs", status_code=202)
def create_job(pid: str, body: ProjectJobBody, request: Request) -> dict[str, Any]:
    store, jobs = store_of(request), jobs_of(request)
    try:
        info = store.info(pid)
    except UnknownProject:
        said = UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    video = Path(info.project.video_path)
    if not video.is_file():
        gone = VIDEO_GONE(video=str(video))
        raise HTTPException(422, gone.message) from noticed(ValueError, gone)
    busy = jobs.active(pid)
    if busy is not None:
        raise HTTPException(409, f"job {busy.id} is already running on this project")
    asked: JobBody = body
    only = None
    if body.summary_only:
        lang = body.target_lang or info.project.active_lang
        translated = info.project.state(Step.TRANSLATE, lang)
        if translated.status is not StepStatus.DONE:
            raise refused(409, CUES_NO_TRANSLATION(lang=get_language(lang)))
        own = {
            "source_lang": info.project.source_lang,
            "keep_script": info.project.keep_script,
            "target_lang": lang,
        }
        asked, only = body.model_copy(update=own), Step.SUMMARIZE
    if said := source_refusal(info.project, info.folder, asked.source_lang, asked.keep_script):
        raise refused(409, said)
    options = asked.options()
    options = replace(options, terms=term_lists.for_job(info.folder, options.terms))
    try:
        settings, ports = resolver_of(request)(options, info.folder)
    except OptionsError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        job = jobs.submit(
            pid, video, info.folder, settings, ports, only, partial(store.folder, pid)
        )
    except ProjectBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except UnknownProject:
        said = UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    return job.describe()


def _rerun_plan(
    pid: str, request: Request, asked: RerunBody
) -> tuple[ProjectInfo, rerecognize.Plan]:
    """The project and what a rerun of it would make, or the refusal that the window can show
    before it asks the person to confirm."""
    try:
        info = store_of(request).info(pid)
    except UnknownProject:
        said = UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    if busy := jobs_of(request).active(pid):
        raise HTTPException(409, f"job {busy.id} is already running on this project")
    if said := lost_record_refusal(info.folder, info.project):
        raise refused(409, said)
    made = rerecognize.plan(info.project, info.folder, asked.source_lang, asked.keep_script)
    if made is None:
        raise refused(409, CUES_NO_TRANSLATION(lang=get_language(info.project.active_lang)))
    video = Path(info.project.video_path)
    if not video.is_file():
        raise refused(422, VIDEO_GONE(video=str(video)))
    return info, made


@router.get("/projects/{pid}/rerecognize")
def plan_rerun(
    pid: str, request: Request, source_lang: str | None = None, keep_script: bool | None = None
) -> dict[str, Any]:
    """What running recognition again would make, for the window to say before the person
    confirms. Nothing is started or changed."""
    try:
        asked = RerunBody(source_lang=source_lang, keep_script=keep_script)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    _, made = _rerun_plan(pid, request, asked)
    return {
        "source_lang": made.source_lang,
        "keep_script": made.keep_script,
        "targets": list(made.targets),
        "dropped": list(made.dropped),
        "added": list(made.added),
    }


def _check_space(request: Request, info: ProjectInfo, video: Path) -> None:
    seconds = request.app.state.probe(video) or store_of(request).length_s(info.id)
    needed = rerecognize.space_needed(info.folder, seconds)
    free = shutil.disk_usage(info.folder.parent).free
    if free < needed:
        raise refused(
            507, RERUN_NO_SPACE(needed=str(needed // 1_000_000), free=str(free // 1_000_000))
        )


@router.post("/projects/{pid}/rerecognize", status_code=202)
def rerecognize_project(
    pid: str, request: Request, body: RerunBody | None = None
) -> dict[str, Any]:
    """Run speech recognition again, then translate and summarize into each target of the plan,
    with the settings saved now. The project stays as it is until all of it is whole, and is then
    kept as the backup. Every language is resolved before the job starts, so a missing model
    refuses the request and nothing is written."""
    info, made = _rerun_plan(pid, request, body or RerunBody())
    video = Path(info.project.video_path)
    english = (info.folder / ENGLISH_SUMMARY_FILE).is_file()
    staging = Folders(info.folder).staging
    terms = term_lists.read_choice(info.folder)
    parts: list[tuple[Settings, Ports]] = []
    for target in made.targets:
        options = JobBody(
            source_lang=made.source_lang,
            keep_script=made.keep_script,
            target_lang=target,
            summary_en=english and target == made.targets[-1],
        ).options()
        options = replace(options, terms=terms)
        try:
            parts.append(resolver_of(request)(options, staging))
        except OptionsError as exc:
            raise HTTPException(422, str(exc)) from exc
    _check_space(request, info, video)
    warnings = unique(w for _, ports in parts for w in ports.warnings)
    job = Job(pid, warnings, kind=JobKind.RERECOGNIZE)
    try:
        jobs_of(request).start(
            job,
            partial(rerecognize.run_again, video, info.folder, parts),
            partial(store_of(request).folder, pid),
        )
    except ProjectBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except UnknownProject:
        said = UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    return job.describe()


@router.post("/projects/{pid}/retranslate", status_code=202)
def retranslate_lines(pid: str, body: RetranslateBody, request: Request) -> dict[str, Any]:
    """Translate the lines `ids` of the `target_lang` subtitles again, with the model, prompt,
    glossary and checks the project's translation was made with, and the term lists the
    project has on now, and save the new texts as a person's correction. The job waits behind
    any other, so one model runs at a time. The video is not needed."""
    store, jobs = store_of(request), jobs_of(request)
    try:
        info = store.info(pid)
        lang = get_language(body.target_lang)
    except UnknownProject:
        said = UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    except UnknownLanguage as exc:
        raise HTTPException(422, str(exc)) from exc
    if info.project.state(Step.TRANSLATE, lang.code).status is not StepStatus.DONE:
        raise refused(409, CUES_NO_TRANSLATION(lang=lang))
    lines = {cue.id for cue in store.cues(pid, lang.code)}
    if not lines.issuperset(body.ids):
        raise refused(422, CUES_WRONG_IDS())
    options = JobBody(
        source_lang=info.project.source_lang,
        keep_script=info.project.keep_script,
        target_lang=lang.code,
    ).options()
    options = replace(options, terms=term_lists.read_choice(info.folder))
    try:
        settings, ports = resolver_of(request)(options, info.folder)
    except OptionsError as exc:
        raise HTTPException(422, str(exc)) from exc
    job = Job(pid, ports.warnings, kind=JobKind.RETRANSLATE)

    def progress(step: Progress, done: int, total: int, cue: int) -> None:
        about = {"done": done, "total": total, **({"cue": cue} if cue >= 0 else {})}
        job.on_progress(step, overall=step.fraction, about=about)

    def work(job: Job) -> retranslate.Outcome:
        outcome = retranslate.run(
            partial(store.cues, pid, lang.code),
            partial(store.save_cues, pid, target=lang.code),
            ports.open_llm,
            settings,
            body.ids,
            seed=secrets.randbelow(2**31),
            cancel=job.cancel,
            progress=progress,
        )
        if outcome.terms:
            old = term_fix.read_report(info.folder, lang)
            ids = {line.id for line in outcome.lines}
            term_fix.write_report(info.folder, lang, term_fix.merged(old, outcome.terms, ids))
        return outcome

    try:
        jobs.start(job, work, partial(store.folder, pid))
    except ProjectBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except UnknownProject:
        said = UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    return job.describe()


@router.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request) -> dict[str, Any]:
    return _job(request, job_id).describe()


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, request: Request) -> dict[str, Any]:
    job = _job(request, job_id)
    job.request_cancel()
    return job.describe()


def _frame(event: JobEvent) -> str:
    data = json.dumps({"seq": event.seq, **event.data}, ensure_ascii=False)
    return f"id: {event.seq}\nevent: {event.kind}\ndata: {data}\n\n"


def event_stream(log: EventLog, last_event_id: int | None) -> StreamingResponse:
    async def frames() -> AsyncIterator[str]:
        async for event in log.follow(-1 if last_event_id is None else last_event_id):
            yield ": keepalive\n\n" if event is None else _frame(event)

    return StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers={"cache-control": "no-store", "x-accel-buffering": "no"},
    )


@router.get("/jobs/{job_id}/events")
async def job_events(
    job_id: str,
    request: Request,
    last_event_id: Annotated[int | None, Header()] = None,
) -> StreamingResponse:
    """Server-sent events: `status`, then `progress` events, then one of `done`, `failed` or
    `cancelled`, after which the stream ends. A client that reconnects with `Last-Event-ID`
    gets the events after that one."""
    return event_stream(_job(request, job_id).log, last_event_id)
