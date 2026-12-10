"""Term lists: the library the person keeps, the lists each project has on, and "correct with term
lists" on a finished translation (`backend.core.term_lists`, `backend.core.term_fix`)."""

from __future__ import annotations

import time
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Literal, NoReturn

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.api.deps import refused
from backend.api.jobs import JobBody, TermChoiceBody, resolver_of
from backend.api.projects import jobs_of, store_of
from backend.core import notices, term_fix, term_lists
from backend.core.jobs import Job, JobKind, OptionsError, ProjectBusy
from backend.core.languages import Language, UnknownLanguage
from backend.core.languages import get as get_language
from backend.core.model import Step, StepStatus
from backend.core.notices import noticed
from backend.core.pipeline import Cancelled, Ports, Progress, RunReport, Settings
from backend.core.projects import ProjectInfo, ProjectStore, UnknownProject
from backend.core.term_lists import (
    LibraryUnreadable,
    TermChoice,
    TermLibrary,
    TermList,
    TermListError,
)
from backend.core.translate import GlossaryEntry

router = APIRouter(prefix="/api", tags=["term-lists"])


class EntryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    said: list[str]
    wanted: dict[str, str] = {}
    note: str = ""


class ListBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    langs: list[str] = []
    entries: list[EntryBody] = Field(default=[], max_length=term_lists.MAX_ENTRIES)


class ImportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=4_000_000)
    name: str = Field(min_length=1, max_length=term_lists.MAX_NAME)
    """The name of a CSV list, and of a JSON list that has none: the file's name."""


class ConflictsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    term_lists: TermChoiceBody
    target_lang: str


class FixIdsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[int]


def library_of(request: Request) -> TermLibrary:
    return TermLibrary(request.app.state.user_data)


def _invalid(exc: TermListError) -> NoReturn:
    """Raise the refusal with its notice. A `raise ... from exc` would drop the notice."""
    raise refused(422, notices.TERMS_INVALID(reason=str(exc)))


def _unreadable(exc: LibraryUnreadable) -> NoReturn:
    raise refused(500, notices.TERMS_UNREADABLE(error=str(exc)))


def _lists(library: TermLibrary) -> list[TermList]:
    try:
        return library.lists()
    except LibraryUnreadable as exc:
        _unreadable(exc)


def _save(library: TermLibrary, raw: dict[str, Any], list_id: str) -> dict[str, Any]:
    try:
        return library.save(TermList.parse(raw, list_id)).to_json()
    except TermListError as exc:
        _invalid(exc)
    except LibraryUnreadable as exc:
        _unreadable(exc)


def _known_list(library: TermLibrary, list_id: str) -> TermList:
    found = next((lst for lst in _lists(library) if lst.id == list_id), None)
    if found is None:
        raise refused(404, notices.TERMS_UNKNOWN_LIST(id=repr(list_id)))
    return found


@router.get("/term-lists")
def get_lists(request: Request) -> dict[str, Any]:
    """Every list in the library, entries included, in the order they were made."""
    return {"lists": [lst.to_json() for lst in _lists(library_of(request))]}


@router.post("/term-lists", status_code=201)
def create_list(body: ListBody, request: Request) -> dict[str, Any]:
    return _save(library_of(request), body.model_dump(), "")


@router.put("/term-lists/{list_id}")
def put_list(list_id: str, body: ListBody, request: Request) -> dict[str, Any]:
    library = library_of(request)
    _known_list(library, list_id)
    return _save(library, body.model_dump(), list_id)


@router.delete("/term-lists/{list_id}")
def delete_list(list_id: str, request: Request) -> dict[str, Any]:
    """A project that had the list on keeps its id, which a translation then skips."""
    try:
        deleted = library_of(request).delete(list_id)
    except LibraryUnreadable as exc:
        _unreadable(exc)
    if not deleted:
        raise refused(404, notices.TERMS_UNKNOWN_LIST(id=repr(list_id)))
    return {"deleted": list_id}


@router.post("/term-lists/import", status_code=201)
def import_list(body: ImportBody, request: Request) -> dict[str, Any]:
    """A new list from the text of a file `export` wrote, or a CSV made in a spreadsheet."""
    library = library_of(request)
    try:
        made = term_lists.import_text(body.text, body.name)
        names = {term_lists.term_key(lst.name) for lst in _lists(library)}
        name, n = made.name, 2
        while term_lists.term_key(name) in names:
            name, n = f"{made.name} ({n})", n + 1
        return library.save(replace(made, name=name)).to_json()
    except TermListError as exc:
        _invalid(exc)
    except LibraryUnreadable as exc:
        _unreadable(exc)


@router.get("/term-lists/{list_id}/export")
def export_list(
    list_id: str, request: Request, format: Annotated[Literal["csv", "json"], Query()] = "csv"
) -> Response:
    found = _known_list(library_of(request), list_id)
    if format == "json":
        return Response(term_lists.export_json(found), media_type="application/json")
    return Response(term_lists.export_csv(found), media_type="text/csv; charset=utf-8")


def _target(code: str) -> Language:
    try:
        return get_language(code)
    except UnknownLanguage as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/term-lists/conflicts")
def get_conflicts(body: ConflictsBody, request: Request) -> dict[str, Any]:
    """The terms the chosen lists translate into `target_lang` in more than one way, with the
    list whose translation a run would use now."""
    lang = _target(body.target_lang)
    found = term_lists.conflicts(_lists(library_of(request)), body.term_lists.choice(), lang.code)
    return {
        "conflicts": [
            {
                "key": c.key,
                "term": c.term,
                "options": [{"list": list_id, "text": text} for list_id, text in c.options],
                "chosen": c.chosen,
            }
            for c in found
        ]
    }


def _project(store: ProjectStore, pid: str) -> ProjectInfo:
    try:
        return store.info(pid)
    except UnknownProject:
        said = notices.UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)


@router.get("/projects/{pid}/term-lists")
def get_project_lists(pid: str, request: Request) -> dict[str, Any]:
    """The lists the project has on: what its next translation, correction or added language
    uses."""
    return term_lists.read_choice(_project(store_of(request), pid).folder).to_json()


@router.put("/projects/{pid}/term-lists")
def put_project_lists(pid: str, body: TermChoiceBody, request: Request) -> dict[str, Any]:
    info = _project(store_of(request), pid)
    choice = body.choice()
    with jobs_of(request).exclusive(pid):
        term_lists.write_choice(info.folder, choice)
    return choice.to_json()


def _lang_of(info: ProjectInfo, target_lang: str | None) -> Language:
    return _target(target_lang or info.project.active_lang)


def _report_json(
    report: term_fix.FixReport, current: dict[int, str], lang: Language
) -> dict[str, Any]:
    """`state` of each fix: `applied` while the line has the fixed text, `undone` when it has the
    text before again, `suggested` when that text is a suggestion's that was never applied or was
    undone, and `changed` when the person changed the line since."""

    def state(fix: term_fix.TermFix) -> str:
        now = current.get(fix.cue_id)
        if now == fix.after:
            return "applied"
        if now == fix.before:
            return "suggested" if fix.suggested else "undone"
        return "changed"

    return {
        "lang": lang.code,
        "made_at_ms": report.made_at_ms,
        "looked": report.looked,
        "unchecked": report.unchecked,
        "auto": report.auto,
        "fixes": [
            {
                "id": f.cue_id,
                "before": f.before,
                "after": f.after,
                "terms": list(f.terms),
                "suggested": f.suggested,
                "state": state(f),
            }
            for f in report.fixes
        ],
    }


def _current(store: ProjectStore, pid: str, lang: Language) -> dict[int, str]:
    return {c.id: c.zh for c in store.cues(pid, lang.code)}


@router.get("/projects/{pid}/term-fix")
def get_fixes(
    pid: str, request: Request, target_lang: Annotated[str | None, Query()] = None
) -> dict[str, Any]:
    """The last correction of `target_lang` with term lists, until the person dismisses it.
    `report` is null when there is none."""
    store = store_of(request)
    info = _project(store, pid)
    lang = _lang_of(info, target_lang)
    report = term_fix.read_report(info.folder, lang)
    translated = info.project.state(Step.TRANSLATE, lang.code).status is StepStatus.DONE
    if report is None or not translated:
        return {"report": None}
    return {"report": _report_json(report, _current(store, pid, lang), lang)}


@router.delete("/projects/{pid}/term-fix")
def dismiss_fixes(
    pid: str, request: Request, target_lang: Annotated[str | None, Query()] = None
) -> dict[str, Any]:
    """Close the review. The fixes stay in the subtitles as the person's corrections."""
    info = _project(store_of(request), pid)
    with jobs_of(request).exclusive(pid):
        term_fix.drop_report(info.folder, _lang_of(info, target_lang))
    return {"report": None}


def _set_lines(
    request: Request, pid: str, target_lang: str | None, ids: list[int], *, undo: bool
) -> dict[str, Any]:
    """Put back the text before the fix of each of `ids` (`undo`), or the fixed text again, which
    is how a suggestion is applied. A line the person changed since is left as it is."""
    store, jobs = store_of(request), jobs_of(request)
    info = _project(store, pid)
    lang = _lang_of(info, target_lang)
    report = term_fix.read_report(info.folder, lang)
    if report is None:
        raise refused(404, notices.TERMS_NO_REPORT(lang=lang))
    wanted = set(ids)
    with jobs.exclusive(pid) as busy:
        if busy:
            raise refused(409, notices.CUES_JOB_USING(job=busy))
        cues = store.cues(pid, lang.code)
        by_id = {c.id: c.zh for c in cues}
        swap = {
            f.cue_id: (f.after, f.before) if undo else (f.before, f.after)
            for f in report.fixes
            if f.cue_id in wanted
        }
        changed = [
            replace(c, zh=swap[c.id][1]) if c.id in swap and by_id[c.id] == swap[c.id][0] else c
            for c in cues
        ]
        if changed != cues:
            store.save_cues(pid, changed, lang.code)
    return {"report": _report_json(report, _current(store, pid, lang), lang)}


@router.post("/projects/{pid}/term-fix/undo")
def undo_fixes(
    pid: str,
    body: FixIdsBody,
    request: Request,
    target_lang: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    return _set_lines(request, pid, target_lang, body.ids, undo=True)


@router.post("/projects/{pid}/term-fix/redo")
def redo_fixes(
    pid: str,
    body: FixIdsBody,
    request: Request,
    target_lang: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    return _set_lines(request, pid, target_lang, body.ids, undo=False)


def _fix_body(
    store: ProjectStore,
    pid: str,
    folder: Path,
    settings: Settings,
    ports: Ports,
    entries: tuple[GlossaryEntry, ...],
    job: Job,
) -> RunReport:
    started = time.monotonic()
    lang = settings.lang
    cues = store.cues(pid, lang.code)

    def progress(done: int, total: int) -> None:
        if job.cancel.is_set():
            raise Cancelled("the term check was cancelled")
        share = done / max(total, 1)
        job.on_progress(Progress(Step.TRANSLATE, share), overall=share)

    with ports.open_llm(job.cancel) as session:
        chat = session.translate_for(term_fix.BATCH_LINES) if session.translate_for else None
        report = term_fix.correct(
            cues,
            entries,
            chat or session.translate,
            lang,
            settings.source.toward(lang),
            on_progress=progress,
        )
    if job.cancel.is_set():
        raise Cancelled("the term check was cancelled")
    if term_fix.changes(report):
        store.save_cues(pid, term_fix.apply(cues, report), lang.code)
    term_fix.write_report(folder, lang, report)
    return RunReport((), time.monotonic() - started)


class FixBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_lang: str | None = None


@router.post("/projects/{pid}/term-fix", status_code=202)
def start_fix(pid: str, request: Request, body: FixBody | None = None) -> dict[str, Any]:
    """Correct the finished `target_lang` translation with the lists the project has on. The
    model runs as a job of its own, which the job routes follow; its fixes are saved as the
    person's corrections and listed by `GET .../term-fix`."""
    store, jobs = store_of(request), jobs_of(request)
    info = _project(store, pid)
    lang = _lang_of(info, body.target_lang if body else None)
    if info.project.state(Step.TRANSLATE, lang.code).status is not StepStatus.DONE:
        raise refused(409, notices.CUES_NO_TRANSLATION(lang=lang))
    choice: TermChoice = term_lists.read_choice(info.folder)
    if not choice:
        raise refused(409, notices.TERMS_NONE_ON())
    try:
        entries = library_of(request).entries_for(choice, lang.code)
    except LibraryUnreadable as exc:
        _unreadable(exc)
    if not entries:
        raise refused(409, notices.TERMS_NONE_FOR_LANGUAGE(lang=lang))
    if busy := jobs.active(pid):
        raise refused(409, notices.CUES_JOB_USING(job=busy.id))
    options = JobBody(
        source_lang=info.project.source_lang,
        keep_script=info.project.keep_script,
        target_lang=lang.code,
    ).options()
    try:
        settings, ports = resolver_of(request)(replace(options, terms=choice), info.folder)
    except OptionsError as exc:
        raise HTTPException(422, str(exc)) from exc
    job = Job(pid, ports.warnings, kind=JobKind.TERM_FIX)
    job.languages = (settings.source_lang, settings.target_lang)
    body_fn = partial(_fix_body, store, pid, info.folder, settings, ports, entries)
    try:
        jobs.start(job, body_fn, partial(store.folder, pid))
    except ProjectBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except UnknownProject:
        said = notices.UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    return job.describe()
