from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.api.deps import refused
from backend.api.projects import jobs_of, store_of
from backend.core.jobs import (
    EventLog,
    Job,
    JobEvent,
    JobOptions,
    OptionsError,
    ProjectBusy,
    Resolver,
)
from backend.core.languages import get as get_language
from backend.core.model import DEFAULT_SOURCE, Step, StepStatus
from backend.core.notices import CUES_NO_TRANSLATION, UNKNOWN_PROJECT, VIDEO_GONE, noticed
from backend.core.pipeline import source_refusal
from backend.core.projects import UnknownProject
from backend.core.source_langs import default_engine, default_target, get_source
from backend.core.translate import BATCH_SIZE, GlossaryEntry
from backend.manager.profiles import QWEN3_8B

router = APIRouter(prefix="/api", tags=["jobs"])


class GlossaryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    term: str = Field(min_length=1)
    zh: str = ""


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
    glossary: list[GlossaryBody] = []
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
            tuple(GlossaryEntry(g.term.strip(), g.zh.strip()) for g in self.glossary),
            self.summary_en,
            self.batch_size,
            self.target,
            self.source_lang,
            self.keep_script,
        )


class ProjectJobBody(JobBody):
    summary_only: bool = False
    """Make the summary of `target_lang` over the subtitles the project has, for a run that ended
    before it. No other step runs, so a translation, and what a person corrected in it, is never
    made again for it. The video's own language is used, whatever `source_lang` says."""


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
    try:
        settings, ports = resolver_of(request)(asked.options(), info.folder)
    except OptionsError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        job = jobs.submit(pid, video, info.folder, settings, ports, only)
    except ProjectBusy as exc:
        raise HTTPException(409, str(exc)) from exc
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
