"""Background runs of the pipeline, and the events a client follows them by.

`JobBook` owns every job. Jobs run one at a time on one worker thread, because there is one GPU,
and a project has at most one job that is not finished. A job's story is its `EventLog`, an
append-only list that late subscribers replay from the start. Nothing here knows about HTTP.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from collections.abc import AsyncIterator, Callable, Generator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from pathlib import Path

from backend.core import project_folders, redo_range, retranslate
from backend.core.model import DEFAULT_SOURCE, Step
from backend.core.notices import Notice, from_json, notices_of, to_json
from backend.core.pipeline import (
    Cancelled,
    PipelineError,
    Ports,
    Progress,
    RunReport,
    Settings,
    run,
)
from backend.core.project_folders import FilesInUse
from backend.core.source_langs import default_target
from backend.core.term_lists import TermChoice

log = logging.getLogger(__name__)

KEEPALIVE_S = 15.0
"""Overall share of each step, from the step times of a 38-minute talk (translation dominates)."""
STEP_WEIGHTS: Mapping[Step, float] = {
    Step.AUDIO: 0.01,
    Step.VAD: 0.03,
    Step.ASR: 0.12,
    Step.SEGMENT: 0.01,
    Step.TRANSLATE: 0.74,
    Step.EXPORT: 0.01,
    Step.SUMMARIZE: 0.08,
}
BEFORE: Mapping[Step, float] = {
    step: sum(w for s, w in STEP_WEIGHTS.items() if list(Step).index(s) < index)
    for index, step in enumerate(Step)
}


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def finished(self) -> bool:
        return self in (JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED)


class JobKind(StrEnum):
    RUN = "run"
    SUMMARY = "summary"
    RERECOGNIZE = "rerecognize"
    TERM_FIX = "term_fix"
    """Correct a finished translation with the term lists that are on (`term_fix`)."""
    RETRANSLATE = "retranslate"
    """Lines of a finished translation that a person asked the model for again."""
    REDO_RANGE = "redo_range"
    """One part of the video recognised again (`redo_range`)."""


class EventKind(StrEnum):
    STATUS = "status"
    PROGRESS = "progress"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class JobEvent:
    seq: int
    kind: str
    data: Mapping[str, object]
    last: bool = False


class EventLog:
    """Events in order. `append` is called from the worker thread, `follow` from the event loop."""

    def __init__(self) -> None:
        self._events: list[JobEvent] = []
        self._lock = threading.Lock()
        self._waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []

    def append(self, kind: StrEnum, data: Mapping[str, object], *, last: bool = False) -> None:
        """`last` ends the stream of every follower after this event."""
        with self._lock:
            self._events.append(JobEvent(len(self._events), kind, data, last))
            waiters = list(self._waiters)
        for loop, wake in waiters:
            loop.call_soon_threadsafe(wake.set)

    def snapshot(self) -> list[JobEvent]:
        with self._lock:
            return list(self._events)

    async def follow(self, after: int = -1) -> AsyncIterator[JobEvent | None]:
        """Every event with `seq > after`, then new ones, ending after the last event.
        Yields None every `KEEPALIVE_S` seconds of silence."""
        wake = asyncio.Event()
        entry = (asyncio.get_running_loop(), wake)
        with self._lock:
            self._waiters.append(entry)
        try:
            while True:
                wake.clear()
                with self._lock:
                    pending = self._events[after + 1 :]
                for event in pending:
                    yield event
                    after = event.seq
                    if event.last:
                        return
                if pending:
                    continue
                try:
                    await asyncio.wait_for(wake.wait(), KEEPALIVE_S)
                except TimeoutError:
                    yield None
        finally:
            with self._lock:
                self._waiters.remove(entry)


@dataclass(frozen=True, slots=True)
class JobOptions:
    """What a client may choose. Paths to programs are not here, so a request cannot run one."""

    engine: str
    llm: str
    llm_model: str | None
    cpu: bool
    summary_en: bool
    batch_size: int
    target_lang: str = ""
    """Empty takes the source's own default, so after construction it is always a code."""
    source_lang: str = DEFAULT_SOURCE
    keep_script: bool = False
    terms: TermChoice | None = None
    """The term lists the translation uses. None is the ones the project in the folder the
    options are resolved for remembers (`term_lists.read_choice`)."""

    def __post_init__(self) -> None:
        if not self.target_lang:
            object.__setattr__(self, "target_lang", default_target(self.source_lang))


class OptionsError(ValueError):
    """The options name a model, engine or file that cannot be used."""


class ProjectBusy(Exception):
    """The project already has a job that is not finished."""

    def __init__(self, job_id: str) -> None:
        super().__init__(f"the project already has an unfinished job {job_id}")
        self.job_id = job_id


Resolver = Callable[[JobOptions, Path], tuple[Settings, Ports]]
Admit = Callable[[], object]
Result = RunReport | retranslate.Outcome | redo_range.Result
Body = Callable[["Job"], Result]


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def _report_json(report: RunReport) -> dict[str, object]:
    return {
        "total_s": round(report.total_s, 3),
        "edits_kept": report.edits_kept,
        "edits_unmatched": report.edits_unmatched,
        "summary_degraded": report.summary_degraded,
        "failed_cues": list(report.failed_cues),
        "english_cues": list(report.english_cues),
        "steps": [
            {"step": r.step.value, "ran": r.ran, "seconds": round(r.seconds, 3)}
            for r in report.steps
        ],
    }


def _lines_json(outcome: retranslate.Outcome) -> list[dict[str, object]]:
    return [
        {
            "id": line.id,
            "result": line.result.value,
            **({"error": line.error, "error_notices": to_json(line.notices)} if line.error else {}),
        }
        for line in outcome.lines
    ]


def _redo_json(result: redo_range.Result) -> dict[str, object]:
    return {
        "start_ms": result.span.start_ms,
        "end_ms": result.span.end_ms,
        "cues_before": result.cues_before,
        "cues_after": result.cues_after,
        "summary_stale": result.summary_stale,
        "failed_cues": {lang: list(ids) for lang, ids in result.failed.items()},
    }


def _done_json(result: Result) -> dict[str, object]:
    if isinstance(result, redo_range.Result):
        return _redo_json(result)
    if isinstance(result, retranslate.Outcome):
        return {"lines": _lines_json(result)}
    return {"report": _report_json(result)}


def warned(warnings: tuple[Notice, ...]) -> dict[str, object]:
    """The warnings of a run for a reply or an event: their sentences, and the notices beside
    them. A run without any adds no field."""
    if not warnings:
        return {}
    return {"warnings": [n.message for n in warnings], "warnings_notices": to_json(warnings)}


class Job:
    def __init__(
        self,
        project_id: str,
        warnings: tuple[Notice, ...] = (),
        only: Step | None = None,
        kind: JobKind | None = None,
    ) -> None:
        self.warnings = warnings
        self.only = only
        """The one step this job runs, or None for a whole run."""
        self.languages: tuple[str, str] | None = None
        """The video language and the subtitle language of a run, before the project says so."""
        self.kind = kind or (JobKind.RUN if only is None else JobKind.SUMMARY)
        self.interrupted = False
        """Set when the service closes on a job nobody cancelled, so what it built is kept."""
        self.id = uuid.uuid4().hex
        self.project_id = project_id
        self.created_at_ms = _now_ms()
        self.log = EventLog()
        self.cancel = threading.Event()
        self.done = threading.Event()
        self.outcome: Mapping[str, object] = {}
        self._status = JobStatus.QUEUED
        self._step: Step | None = None
        self._overall = 0.0
        self._error: str | None = None
        self._error_notices: tuple[Notice, ...] = ()
        self._lock = threading.Lock()
        self.log.append(EventKind.STATUS, {"status": JobStatus.QUEUED.value, **warned(warnings)})

    @property
    def status(self) -> JobStatus:
        with self._lock:
            return self._status

    def describe(self) -> dict[str, object]:
        with self._lock:
            return {
                "id": self.id,
                "project_id": self.project_id,
                "kind": self.kind.value,
                "status": self._status.value,
                "cancel_requested": self.cancel.is_set(),
                "step": self._step.value if self._step else None,
                "overall": self._overall,
                "error": self._error,
                "error_notices": to_json(self._error_notices),
                "created_at_ms": self.created_at_ms,
                **warned(self.warnings),
            }

    def start(self) -> bool:
        """Move from queued to running. False when the job was cancelled while it waited."""
        with self._lock:
            if self._status is not JobStatus.QUEUED:
                return False
            self._status = JobStatus.RUNNING
            self.log.append(EventKind.STATUS, {"status": JobStatus.RUNNING.value})
            return True

    def on_progress(
        self,
        progress: Progress,
        *,
        overall: float | None = None,
        about: Mapping[str, object] | None = None,
    ) -> None:
        """Overall progress never goes back, even where a step restarts its own counter. A job of
        several runs says how far it is as a whole (`overall`) and which one this is (`about`)."""
        with self._lock:
            if self._status is not JobStatus.RUNNING:
                return
            share = progress.fraction if overall is None else overall
            if overall is None and self.only is None:
                share = BEFORE[progress.step] + STEP_WEIGHTS[progress.step] * progress.fraction
            self._overall = max(self._overall, round(share, 4))
            self._step = progress.step
            self.log.append(
                EventKind.PROGRESS,
                {
                    "step": progress.step.value,
                    "fraction": progress.fraction,
                    "overall": self._overall,
                    "message": progress.message,
                    **(about or {}),
                },
            )

    def request_cancel(self) -> None:
        """Ask the run to stop. A job that has not started finishes at once, a running one when
        its current step notices, which is after its child processes are stopped."""
        with self._lock:
            if self._status.finished:
                return
            self.cancel.set()
            if self._status is JobStatus.QUEUED:
                self._finish(JobStatus.CANCELLED, EventKind.CANCELLED, {})

    def finish(self, status: JobStatus, kind: EventKind, data: Mapping[str, object]) -> None:
        with self._lock:
            if not self._status.finished:
                self._finish(status, kind, data)

    def _finish(self, status: JobStatus, kind: EventKind, data: Mapping[str, object]) -> None:
        self._status = status
        if status is JobStatus.FAILED:
            self._error = str(data.get("error"))
            self._error_notices = from_json(data.get("error_notices"))
        if status is JobStatus.DONE:
            self._overall = 1.0
        self.outcome = data
        self.log.append(kind, {**data, "overall": self._overall}, last=True)
        self.done.set()


class JobBook:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vst-job")
        self._submit_listeners: list[Callable[[], None]] = []
        self._end_listeners: list[Callable[[str], None]] = []

    def on_submit(self, listener: Callable[[], None]) -> None:
        """Call `listener` after each job is registered, by any caller. It runs outside the book
        lock."""
        self._submit_listeners.append(listener)

    def on_end(self, listener: Callable[[str], None]) -> None:
        """Call `listener` with the project id after each job has ended. It runs outside the book
        lock."""
        self._end_listeners.append(listener)

    def _ended(self, project_id: str) -> None:
        for listener in self._end_listeners:
            listener(project_id)

    def busy(self) -> bool:
        """Whether any job, of any project, has not finished."""
        with self._lock:
            return any(not job.status.finished for job in self._jobs.values())

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def active(self, project_id: str) -> Job | None:
        with self._lock:
            return self._active(project_id)

    def _active(self, project_id: str) -> Job | None:
        return next(
            (
                job
                for job in self._jobs.values()
                if job.project_id == project_id and not job.status.finished
            ),
            None,
        )

    @contextmanager
    def exclusive(self, project_id: str) -> Generator[str | None]:
        """Hold off new jobs for the project while the caller works on its files. Yields the id
        of the unfinished job that already uses it, or None."""
        with self._lock:
            busy = self._active(project_id)
            yield busy.id if busy else None

    def submit(
        self,
        project_id: str,
        video: Path,
        folder: Path,
        settings: Settings,
        ports: Ports,
        only: Step | None = None,
        admit: Admit | None = None,
    ) -> Job:
        job = Job(project_id, ports.warnings, only)
        job.languages = (settings.source_lang, settings.target_lang)
        return self.start(job, partial(_pipeline, video, folder, settings, ports), admit)

    def start(self, job: Job, body: Body, admit: Admit | None = None) -> Job:
        """Register `job` and queue `body` to do its work on the one worker. Raises `ProjectBusy`
        while its project has a job that is not finished.

        `admit` runs with the book held, so it and `exclusive` never overlap. It raises when the
        project is no longer one a job may start on."""
        with self._lock:
            busy = self._active(job.project_id)
            if busy is not None:
                raise ProjectBusy(busy.id)
            if admit is not None:
                admit()
            self._jobs[job.id] = job
        work = self._pool.submit(_work, job, body)
        work.add_done_callback(lambda _: self._ended(job.project_id))
        for listener in self._submit_listeners:
            listener()
        return job

    def shutdown(self) -> None:
        """Cancel everything and wait for the running job to stop its child processes."""
        with self._lock:
            jobs = list(self._jobs.values())
        for job in jobs:
            job.interrupted = not job.cancel.is_set()
            job.request_cancel()
        self._pool.shutdown(wait=True, cancel_futures=True)
        for job in jobs:
            job.finish(JobStatus.CANCELLED, EventKind.CANCELLED, {})


def _failure(error: str, exc: Exception) -> dict[str, object]:
    return {"error": error, "error_notices": to_json(notices_of(exc, error))}


def _pipeline(video: Path, folder: Path, settings: Settings, ports: Ports, job: Job) -> RunReport:
    project_folders.claim(folder)
    return run(
        video,
        folder,
        settings,
        ports,
        progress=job.on_progress,
        cancel=job.cancel,
        only=job.only,
    )


def _work(job: Job, body: Body) -> None:
    if not job.start():
        return
    try:
        result = body(job)
    except Cancelled:
        job.finish(JobStatus.CANCELLED, EventKind.CANCELLED, {})
    except PipelineError as exc:
        data = _failure(str(exc), exc) | {"step": exc.step.value}
        job.finish(JobStatus.FAILED, EventKind.FAILED, data)
    except FilesInUse as exc:
        job.finish(JobStatus.FAILED, EventKind.FAILED, _failure(str(exc), exc))
    except Exception as exc:
        log.exception("job %s crashed", job.id)
        data = _failure(f"{type(exc).__name__}: {exc}", exc)
        job.finish(JobStatus.FAILED, EventKind.FAILED, data)
    else:
        job.finish(JobStatus.DONE, EventKind.DONE, _done_json(result))
