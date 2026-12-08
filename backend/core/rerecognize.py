"""Run speech recognition again on a translated project, and keep it as it is until the new results
are whole.

The rerun builds the plan's languages in the staging folder with the ordinary pipeline, so none of
its refusals and not its pin on a translated project is weakened for it. Only whole results are
swapped in (`project_folders`).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Literal, cast

from backend.core import notices, project_folders, recognition
from backend.core.jobs import BEFORE, STEP_WEIGHTS, Job
from backend.core.languages import get as get_language
from backend.core.model import LANG_STEPS, FormatError, Project, Step, StepStatus
from backend.core.notices import noticed
from backend.core.pipeline import (
    PROJECT_JSON,
    Cancelled,
    File,
    PipelineError,
    Ports,
    Progress,
    RunReport,
    Settings,
    finished_languages,
    forget_other_languages,
    keeps_script,
    run,
    speech_key,
)
from backend.core.project_folders import RERUN_JSON, Folders
from backend.core.source_langs import default_target, get_source
from backend.core.subtitle_io import parse_project, read_text_file, write_text_file

log = logging.getLogger(__name__)

AUDIO_BYTES_PER_S = 32_000
"""`audio.wav` is 16 kHz, mono, 16 bits."""
SPARE_BYTES = 50_000_000


@dataclass(frozen=True, slots=True)
class Plan:
    """What a rerun makes. `targets` are made in this order, and the last one ends as the active
    language. `dropped` are translated now, but speech in `source_lang` cannot be translated into
    them, so they stay in the backup only. `added` is the source's default target, made when none
    of the finished languages is possible."""

    source_lang: str
    keep_script: bool
    targets: tuple[str, ...]
    dropped: tuple[str, ...]
    added: tuple[str, ...]


def plan(
    project: Project, folder: Path, source_lang: str | None, keep_script: bool | None
) -> Plan | None:
    """The plan for a rerun of `project`, or None when it has no finished translation. None for
    `source_lang` keeps the project's. None for `keep_script` keeps it only if the video language
    stays, else it is off."""
    finished = finished_languages(project, folder)
    if not finished:
        return None
    source = get_source(source_lang or project.source_lang)
    if keep_script is None:
        keep_script = source.code == project.source_lang and project.keep_script
    ordered = sorted(finished, key=lambda lang: lang == project.active_lang)
    targets = tuple(lang for lang in ordered if source.supports(get_language(lang)))
    dropped = tuple(lang for lang in ordered if lang not in targets)
    added = () if targets else (default_target(source.code),)
    keep = keeps_script(source.code, keep_script)
    return Plan(source.code, keep, targets or added, dropped, added)


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def space_needed(live: Path, video_s: float) -> int:
    """The free bytes a rerun asks for: its audio and a fifth more, less the staged audio, plus
    `SPARE_BYTES`. `video_s` is the length of the video as far as known."""
    audio = max(_size(live / File.AUDIO), int(video_s * AUDIO_BYTES_PER_S))
    staging = Folders(live).staging
    held = _size(staging / File.AUDIO) if _own(staging) else 0
    return max(0, audio * 6 // 5 - held) + SPARE_BYTES


def _marker(staging: Path) -> dict[str, Any]:
    try:
        raw: Any = json.loads(read_text_file(staging / RERUN_JSON))
    except (OSError, ValueError):
        return {}
    return cast("dict[str, Any]", raw) if isinstance(raw, dict) else {}


def _project_in(folder: Path) -> Project | None:
    try:
        return parse_project(read_text_file(folder / PROJECT_JSON))
    except (OSError, FormatError):
        return None


@dataclass(frozen=True, slots=True)
class Pending:
    """A rerun that did not end in a swap. `stopped` is in the staging folder, `step` the first not
    done, or None. `ready` is whole and not yet swapped in."""

    state: Literal["stopped", "ready"]
    step: Step | None
    source_lang: str
    keep_script: bool


def pending(live: Path) -> Pending | None:
    with project_folders.LOCK:
        return _pending(Folders(live))


def _own(folder: Path) -> bool:
    """Whether `folder` is there and is no link, so that this code may have made it."""
    return folder.is_dir() and not project_folders.is_link(folder)


def _pending(folders: Folders) -> Pending | None:
    if _own(folders.ready):
        project = _project_in(folders.ready)
        if project is None:
            return None
        return Pending("ready", None, project.source_lang, project.keep_script)
    if not _own(folders.staging):
        return None
    marker = _marker(folders.staging)
    source, keep = marker.get("source_lang"), marker.get("keep_script")
    if not isinstance(source, str) or not isinstance(keep, bool):
        return None
    project = _project_in(folders.staging)
    if project is None:
        return Pending("stopped", Step.AUDIO, source, keep)
    step = next((s for s in Step if project.steps[s].status is not StepStatus.DONE), None)
    return Pending("stopped", step, source, keep)


@dataclass(frozen=True, slots=True)
class Backup:
    """The results a swap replaced. `made_at_ms` is when they were last worked on."""

    made_at_ms: int
    langs: tuple[str, ...]
    source_lang: str
    keep_script: bool


def previous(live: Path) -> Backup | None:
    return backup_in(Folders(live).previous)


def backup_in(folder: Path) -> Backup | None:
    """The backup that `folder` holds, or None when it holds no record that can be used."""
    with project_folders.LOCK:
        project = _project_in(folder)
        if project is None:
            return None
        langs = tuple(finished_languages(project, folder))
    parked = (state for states in project.parked.values() for state in states.values())
    made = max((s.updated_at_ms or 0 for s in (*project.steps.values(), *parked)), default=0)
    return Backup(made, langs, project.source_lang, project.keep_script)


class NoBackup(Exception):
    """There are no earlier results that can be put back."""


class BackupChanged(Exception):
    """The backup is not the one the caller saw."""


def put_back(live: Path, made_at_ms: int) -> None:
    """Swap the backup made at `made_at_ms` back in. The results it replaces become the backup, so
    putting that back undoes this. Naming the backup makes a request that is sent twice put back
    once."""
    with project_folders.LOCK:
        project_folders.hold_back(live)
        backup = previous(live)
        if backup is None:
            raise noticed(NoBackup, notices.RERUN_NO_BACKUP())
        if backup.made_at_ms != made_at_ms:
            raise noticed(BackupChanged, notices.RERUN_BACKUP_CHANGED())
        project_folders.put_back(Folders(live))


def _drop(staging: Path) -> None:
    """Remove what a cancelled rerun built, as far as the system allows. The marker goes first, so
    that what stays is never taken up again."""
    with suppress(OSError, project_folders.FilesInUse):
        (staging / RERUN_JSON).unlink(missing_ok=True)
        project_folders.remove(staging)


def _resumable(staging: Path, speech: str) -> bool:
    """Whether this rerun may take up what an earlier one left in `staging`."""
    marker = _marker(staging)
    if marker.get("speech") != speech or marker.get("revision") != recognition.REVISION:
        return False
    if not (staging / PROJECT_JSON).is_file():
        return True
    project = _project_in(staging)
    if project is None:
        return False
    spoken = staging / get_source(project.source_lang).files.subs
    return spoken.is_file() or not finished_languages(project, staging)


def _prepare(folders: Folders, video: Path, parts: Sequence[Settings]) -> None:
    """Take up the staging folder of an earlier attempt at the same speech, else start a new
    one. Of an earlier attempt only the languages of `parts` are kept."""
    settings = parts[0]
    speech = speech_key(settings, video)
    if folders.staging.exists() and not _resumable(folders.staging, speech):
        project_folders.remove(folders.staging)
    folders.staging.mkdir(parents=True, exist_ok=True)
    forget_other_languages(folders.staging, parts)
    marker = {
        "speech": speech,
        "revision": recognition.REVISION,
        "source_lang": settings.source_lang,
        "keep_script": settings.keep_script,
    }
    write_text_file(folders.staging / RERUN_JSON, json.dumps(marker) + "\n")


_LATER_SHARE = sum(STEP_WEIGHTS[step] for step in LANG_STEPS)


def _overall(progress: Progress, part: int, parts: int) -> float:
    """The share of a rerun that is done. The first language carries the speech steps, and each
    later one only its own steps."""
    done = BEFORE[progress.step] + STEP_WEIGHTS[progress.step] * progress.fraction
    if part:
        done = 1.0 + (part - 1) * _LATER_SHARE + done - BEFORE[Step.TRANSLATE]
    return done / (1.0 + (parts - 1) * _LATER_SHARE)


def _report(job: Job, part: int, parts: int, lang: str, at: Progress) -> None:
    """The speech steps of a later language are already done, so they are not reported."""
    if part and at.step not in LANG_STEPS:
        return
    about = {"lang": lang, "part": part + 1, "parts": parts}
    job.on_progress(at, overall=_overall(at, part, parts), about=about)


def run_again(
    video: Path, live: Path, parts: Sequence[tuple[Settings, Ports]], job: Job
) -> RunReport:
    """Make every part, one target language each over the same speech, and swap the results in.

    The live project is not changed until all of them are whole. A failure keeps what was built
    for the next call to resume, and so does a service that closes. A cancel removes it. A summary
    that fails is left out when the live project had none in that language either.

    Returns the report of the last language, empty when its summary was left out."""
    folders = Folders(live)
    project_folders.claim(live)
    old = parse_project(read_text_file(live / PROJECT_JSON))
    report = RunReport((), 0.0)
    try:
        _prepare(folders, video, [settings for settings, _ in parts])
        for part, (settings, ports) in enumerate(parts):
            progress = partial(_report, job, part, len(parts), settings.target_lang)
            try:
                report = run(
                    video, folders.staging, settings, ports, progress=progress, cancel=job.cancel
                )
            except PipelineError as exc:
                had = old.state(Step.SUMMARIZE, settings.target_lang).status is StepStatus.DONE
                if exc.step is not Step.SUMMARIZE or had:
                    raise
                log.warning("the rerun goes on without a summary: %s", exc)
                report = RunReport((), 0.0)
        if job.cancel.is_set():
            raise Cancelled("cancelled before the new results were put in place")
    except Cancelled:
        if not job.interrupted:
            _drop(folders.staging)
        raise
    project_folders.commit(folders)
    project_folders.swap_in(folders)
    return report
