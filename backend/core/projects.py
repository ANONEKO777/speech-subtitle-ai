"""Projects on disk, as the API sees them.

A project is a folder under `root` named by the id of its video, so creating the same project
twice finds the same folder and a restarted service finds every project without an index. The
files inside belong to the pipeline. This module reads them, and saves corrected cues through
`pipeline.save_edited_cues`.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from collections.abc import Sequence
from dataclasses import astuple, dataclass, replace
from pathlib import Path
from typing import Literal, cast

from backend.core import cue_edits, notices, project_folders, redo_files
from backend.core.cue_edits import CueProblem
from backend.core.damaged import ProblemLog, set_aside
from backend.core.jsontext import parse_json
from backend.core.languages import ENGLISH, LANGUAGES, get
from backend.core.line_breaks import to_screens
from backend.core.model import Cue, FormatError, Project, Step, StepStatus
from backend.core.notices import noticed, notices_of
from backend.core.pipeline import PROJECT_JSON, File, lost_record_refusal, save_edited_cues
from backend.core.playback import Playback, read_playback, shift_cues, write_playback
from backend.core.project_folders import THUMB, FilesInUse
from backend.core.source_langs import SOURCES, get_source
from backend.core.subtitle_io import (
    RenderLang,
    parse_project,
    parse_subs,
    read_text_file,
    render_api_subs,
    render_ass,
    render_project,
    render_srt,
    render_vtt,
    write_bytes_file,
    write_text_file,
)
from backend.core.summarize import ENGLISH_SUMMARY_FILE, Lang

log = logging.getLogger(__name__)

SubFormat = Literal["srt", "vtt", "ass", "json"]
_ID = re.compile(r"[0-9a-f]{16}")
MEDIA_TYPES: dict[SubFormat, str] = {
    "srt": "application/x-subrip",
    "vtt": "text/vtt",
    "ass": "text/x-ssa",
    "json": "application/json",
}


_KNOWN_FILES = tuple(
    dict.fromkeys(
        [
            *(f.value for f in File),
            *(name for lang in LANGUAGES.values() for name in astuple(lang.files)),
            *(name for source in SOURCES.values() for name in astuple(source.files)),
        ]
    )
)


class UnknownProject(LookupError):
    pass


class UnreadableProject(UnknownProject):
    """The folder of this video holds a record that this version cannot use, or translations that
    no record accounts for. It is left as it is."""


def _is_damaged(path: Path) -> bool:
    """Whether `path` holds no project at all: bytes that are no JSON, or no object with a schema
    version. A project that another version wrote is not damage."""
    try:
        raw = parse_json(read_text_file(path))
    except ValueError:
        return True
    return not isinstance(raw, dict) or "schema_version" not in raw


class NotReady(Exception):
    """The file asked for does not exist yet because a step has not finished."""


class BadCues(ValueError):
    """Corrected cues that do not fit the project's cues. `problems` names the cues at fault."""

    def __init__(self, message: str, problems: Sequence[CueProblem] = ()) -> None:
        super().__init__(message)
        self.problems = tuple(problems)


def project_id(video: Path) -> str:
    key = os.path.normcase(os.path.abspath(video))
    return hashlib.blake2b(key.encode("utf-8"), digest_size=8).hexdigest()


@dataclass(frozen=True, slots=True)
class ProjectInfo:
    id: str
    folder: Path
    project: Project
    files: dict[str, Path]


class ProjectStore:
    def __init__(self, root: Path, problems: ProblemLog | None = None) -> None:
        self.root = root
        self._problems = problems

    def create(self, video: Path) -> tuple[ProjectInfo, bool]:
        """Make the project for `video`, or find it. Returns the project and whether it is new.

        A `project.json` too damaged to read is moved aside, and a new project is started over the
        files of the folder. One this version cannot use raises `UnreadableProject`, and so does a
        folder whose translations its record cannot account for (`lost_record_refusal`), before
        anything in it is touched. A readable record with a finished translation of its own is
        found all the same, so that the person can open it: a run on it still refuses.

        A swap that stopped with no live project is finished first, and so is a deletion of the
        same video that stopped, so that nothing of the deleted project is taken up."""
        pid = project_id(video)
        folder = self.root / pid
        path = folder / PROJECT_JSON
        with project_folders.LOCK:
            if not path.is_file() or project_folders.is_being_deleted(folder):
                self._settle(folder)
            damaged = path.is_file() and _is_damaged(path)
            created = damaged or not path.is_file()
            if created:
                self._refuse_lost(folder, None)
                if damaged:
                    self._set_aside(path)
                folder.mkdir(parents=True, exist_ok=True)
                write_text_file(path, render_project(Project(str(video.absolute()))))
        try:
            info = self.info(pid)
        except UnknownProject as exc:
            said = notices.PROJECT_UNREADABLE(file=str(path), error=str(exc.__cause__))
            raise noticed(UnreadableProject, said) from exc
        translated = any(
            states[Step.TRANSLATE].status is StepStatus.DONE
            for states in info.project.languages().values()
        )
        if not created and not translated:
            self._refuse_lost(folder, info.project)
        return info, created

    @staticmethod
    def _settle(folder: Path) -> None:
        try:
            project_folders.settle(folder)
        except FilesInUse as exc:
            raise noticed(UnreadableProject, notices_of(exc)[0]) from exc

    @staticmethod
    def _refuse_lost(folder: Path, project: Project | None) -> None:
        if said := lost_record_refusal(folder, project):
            raise noticed(UnreadableProject, said)

    def _set_aside(self, path: Path) -> None:
        said = notices.PROJECT_SET_ASIDE(file=str(path), moved=str(set_aside(path)))
        log.warning("%s", said.message)
        if self._problems:
            self._problems.add(said)

    def folder(self, pid: str) -> Path:
        folder = self.root / pid
        if (
            not _ID.fullmatch(pid)
            or not (folder / PROJECT_JSON).is_file()
            or project_folders.is_being_deleted(folder)
        ):
            raise UnknownProject(pid)
        return folder

    def info(self, pid: str) -> ProjectInfo:
        with project_folders.LOCK:
            folder = self.folder(pid)
            try:
                project = parse_project(read_text_file(folder / PROJECT_JSON))
            except FormatError as exc:
                raise UnknownProject(f"{pid}: {exc}") from exc
            files = {name: folder / name for name in _KNOWN_FILES if (folder / name).is_file()}
        return ProjectInfo(pid, folder, project, files)

    @staticmethod
    def _source_subs(info: ProjectInfo) -> str:
        return get_source(info.project.source_lang).files.subs

    def _done(self, info: ProjectInfo, step: Step, lang: str) -> bool:
        return info.project.state(step, lang).status is StepStatus.DONE

    def active_lang(self, pid: str) -> str:
        """The language the project was last worked on."""
        return self.info(pid).project.active_lang

    def cues(self, pid: str, target: str | None = None) -> list[Cue]:
        """The cues translated into `target` (the active language by default) once translation
        has finished, else the English ones."""
        info = self.info(pid)
        project_folders.settle_redo(info.folder)
        lang = get(target or info.project.active_lang)
        if self._done(info, Step.TRANSLATE, lang.code):
            return parse_subs(read_text_file(info.folder / lang.files.subs))
        if self._done(info, Step.SEGMENT, lang.code):
            return parse_subs(read_text_file(info.folder / self._source_subs(info)))
        raise noticed(NotReady, notices.CUES_NO_SUBTITLES())

    def subtitles(
        self, pid: str, lang: RenderLang, fmt: SubFormat, target: str | None = None
    ) -> str:
        """`lang` picks which texts to show. `zh` is the text in the target language, whatever
        language `target` is."""
        info = self.info(pid)
        code = get(target or info.project.active_lang).code
        if lang != "en" and not self._done(info, Step.TRANSLATE, code):
            raise noticed(NotReady, notices.CUES_NO_TRANSLATION(lang=get(code)))
        if fmt == "ass" and lang != "bilingual":
            raise ValueError("ass is only available as bilingual")
        cues = self.cues(pid, code)
        screen = get_source(info.project.source_lang).toward(get(code)).screen
        if fmt != "json":
            if lang != "en":
                cues = to_screens(cues, get(code).wrap, screen)
            cues = shift_cues(cues, read_playback(info.folder).offset_ms)
        match fmt:
            case "srt":
                return render_srt(cues, lang)
            case "vtt":
                return render_vtt(cues, lang)
            case "ass":
                return render_ass(cues, get(code).wrap, screen)
            case "json":
                return render_api_subs(cues, get(code).wrap, None if lang == "en" else screen)

    def summary(self, pid: str, lang: Lang | None = None) -> bytes:
        info = self.info(pid)
        code = lang or info.project.active_lang
        name = ENGLISH_SUMMARY_FILE if code == ENGLISH else get(code).files.summary
        if code == ENGLISH:
            done = any(
                states[Step.SUMMARIZE].status is StepStatus.DONE
                for states in info.project.languages().values()
            )
        else:
            done = self._done(info, Step.SUMMARIZE, code)
        if not done or name not in info.files:
            raise NotReady(f"no {code} summary yet: the summarize step has not finished")
        return info.files[name].read_bytes()

    def save_cues(self, pid: str, cues: Sequence[Cue], target: str | None = None) -> None:
        """Replace the translated cues with corrected ones that keep the same ids and English
        lines, and remember which ones changed. The caller makes sure no job is running on the
        project."""
        info = self.info(pid)
        lang = get(target or info.project.active_lang)
        if not self._done(info, Step.TRANSLATE, lang.code):
            raise noticed(NotReady, notices.CUES_NOTHING_TO_CORRECT())
        current = [c.id for c in self.cues(pid, lang.code)]
        if sorted(c.id for c in cues) != sorted(current):
            raise noticed(BadCues, notices.CUES_WRONG_IDS())
        langs = {c.id: c.lang for c in self.cues(pid, lang.code)}
        cues = [replace(c, lang=langs[c.id]) for c in cues]
        origin = cue_edits.origins(info.folder, lang)
        problems = cue_edits.check(self.cues(pid, lang.code), cues, origin)
        if problems:
            raise BadCues(f"{len(problems)} cues cannot be saved", problems)
        project_folders.claim(info.folder)
        cue_edits.record(info.folder, lang, self.cues(pid, lang.code), cues)
        save_edited_cues(info.folder, sorted(cues, key=lambda c: c.id), lang)

    def edited_ids(self, pid: str, target: str | None = None) -> list[int]:
        """The ids of the cues a person corrected in `target` that a rerun kept. An edit whose
        English line changed stays in the edits file and is not listed."""
        info = self.info(pid)
        lang = get(target or info.project.active_lang)
        return [c.id for c in cue_edits.applied(info.folder, lang)]

    def ids(self) -> list[str]:
        """The id of every project on disk."""
        if not self.root.is_dir():
            return []
        with project_folders.LOCK:
            return [d.name for d in self.root.iterdir() if _ID.fullmatch(d.name)]

    def settle_interrupted_runs(self) -> list[str]:
        """Write every step that a stopped service left `running` as `pending`, and return the
        ids of the projects that had one. Call it when the service starts: a step is `running`
        only while a job of this service works on it, and a run ends in `done`, `failed` or
        `pending`, so only a killed process leaves one behind. The step keeps its key, so the next
        run takes it up from its files, and a person who opens the project is offered the same
        way on as for a step that has not run. A part recognised again that a stopped service
        left half swapped in is finished, and one that was not yet decided is dropped."""
        settled: list[str] = []
        for pid in self.ids():
            with project_folders.LOCK:
                try:
                    project = self.info(pid).project
                    redo_files.settle(self.folder(pid))
                    idle = project.without_running()
                    if idle != project:
                        write_text_file(self.folder(pid) / PROJECT_JSON, render_project(idle))
                        settled.append(pid)
                except (UnknownProject, OSError):
                    log.warning("project %s: its steps were not looked at", pid, exc_info=True)
        return settled

    def playback(self, pid: str) -> Playback:
        return read_playback(self.folder(pid))

    def save_playback(self, pid: str, state: Playback) -> None:
        with project_folders.LOCK:
            write_playback(self.folder(pid), state)

    def save_thumbnail(self, pid: str, picture: bytes) -> None:
        """Raises `UnknownProject` for a project deleted while the picture was being made, so that
        nothing is written where it was."""
        with project_folders.LOCK:
            write_bytes_file(self.folder(pid) / THUMB, picture)

    def translated_langs(self, pid: str) -> list[str]:
        info = self.info(pid)
        return [
            lang
            for lang, states in info.project.languages().items()
            if states[Step.TRANSLATE].status is StepStatus.DONE
        ]

    def recorded_video(self, pid: str) -> str | None:
        """The video path of a record, read as far as it can be: also from one that this version
        cannot use. None when it names none."""
        try:
            raw = parse_json(read_text_file(self.folder(pid) / PROJECT_JSON))
        except (OSError, ValueError):
            return None
        video = cast("dict[str, object]", raw).get("video_path") if isinstance(raw, dict) else None
        return video if isinstance(video, str) and video else None

    def length_s(self, pid: str) -> float:
        """The video's length as the player last reported it, else where its last cue ends."""
        seen = self.playback(pid).duration_s
        if seen > 0:
            return seen
        try:
            info = self.info(pid)
            cues = parse_subs(read_text_file(info.folder / self._source_subs(info)))
        except (OSError, FormatError):
            return 0.0
        return cues[-1].end_ms / 1000 if cues else 0.0
