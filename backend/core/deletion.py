"""Delete a video from the library: what the app keeps for it, and nothing of the person's.

The video file, and whatever the person exported, are never touched (`project_folders` removes only
files the app writes). `ask` answers what a deletion would lose, for the window to say before the
person confirms, and `delete` does it only while that answer still holds.

One step decides: `project_folders.mark_deleted`. Before it the video is whole, after it no list
holds the video, and what a held file or a dead process leaves is removed at the next start.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from backend.core import cue_edits, notices, project_folders, rerecognize
from backend.core.damaged import ProblemLog
from backend.core.jobs import JobBook
from backend.core.languages import LANGUAGES
from backend.core.model import FormatError, Project
from backend.core.notices import noticed
from backend.core.pipeline import PROJECT_JSON, finished_languages
from backend.core.project_folders import FilesInUse, Folders, is_link
from backend.core.projects import ProjectStore
from backend.core.queue_runner import QueueRunner
from backend.core.queue_store import QueueItem
from backend.core.render import BurnBook
from backend.core.source_langs import SOURCES
from backend.core.subtitle_io import parse_project, read_text_file

log = logging.getLogger(__name__)


class Refused(Exception):
    """Nothing was deleted. The notice says why."""


@dataclass(frozen=True, slots=True)
class Backup:
    """The earlier results that running recognition again left. Unknown fields are empty."""

    made_at_ms: int
    langs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Contents:
    """What a deletion of one video would lose, and what it would leave. `readable` is whether
    the record could be used: when not, the rest is read from the file names."""

    video_path: str | None
    video_exists: bool
    readable: bool
    subtitle_langs: tuple[str, ...]
    transcript: bool
    """Recognised speech, with or without a translation."""
    edited_lines: int
    unreadable_edits: bool
    summary_langs: tuple[str, ...]
    backup: Backup | None
    pending_rerun: bool
    batch_rows: int
    kept: tuple[str, ...]
    """The paths that stay, because the app did not write them."""
    linked_to: str | None
    """Where the data folder leads when it is a link. Only the link is removed then."""

    @property
    def token(self) -> str:
        text = json.dumps(asdict(self), sort_keys=True)
        return hashlib.blake2b(text.encode("utf-8", "surrogatepass"), digest_size=12).hexdigest()


def _record(folder: Path) -> Project | None:
    try:
        return parse_project(read_text_file(folder / PROJECT_JSON))
    except (OSError, FormatError):
        return None


def _edited(folder: Path) -> tuple[int, bool]:
    count, unreadable = 0, False
    for lang in LANGUAGES.values():
        try:
            count += len(cue_edits.edited(folder, lang))
        except (OSError, ValueError, KeyError, TypeError):
            unreadable = True
    return count, unreadable


def _backup(folders: Folders) -> Backup | None:
    if is_link(folders.previous) or not folders.previous.is_dir():
        return None
    try:
        made = rerecognize.previous(folders.live)
    except (OSError, ValueError):
        made = None
    return Backup(0, ()) if made is None else Backup(made.made_at_ms, made.langs)


def contents(folder: Path, video: str | None, items: list[QueueItem]) -> Contents:
    folders = Folders(folder)
    project = _record(folder)
    if project is None:
        # Only a finished translation is exported as `.ass`.
        langs = [c for c, lang in LANGUAGES.items() if (folder / lang.files.ass).is_file()]
    else:
        video = project.video_path
        langs = finished_languages(project, folder)
    edited, unreadable = _edited(folder)
    return Contents(
        video_path=video,
        video_exists=video is not None and os.path.isfile(video),
        readable=project is not None,
        subtitle_langs=tuple(langs),
        transcript=any((folder / source.files.subs).is_file() for source in SOURCES.values()),
        edited_lines=edited,
        unreadable_edits=unreadable,
        summary_langs=tuple(
            c for c, lang in LANGUAGES.items() if (folder / lang.files.summary).is_file()
        ),
        backup=_backup(folders),
        pending_rerun=any(
            path.is_dir() and not is_link(path) for path in (folders.staging, folders.ready)
        ),
        batch_rows=len(items),
        kept=tuple(sorted(str(p) for p in project_folders.files_that_stay(folder, video))),
        linked_to=os.readlink(folder).removeprefix("\\\\?\\") if is_link(folder) else None,
    )


@dataclass(frozen=True, slots=True)
class Library:
    """Everything that holds something of a video."""

    store: ProjectStore
    jobs: JobBook
    queue: QueueRunner
    burns: BurnBook
    problems: ProblemLog

    @contextmanager
    def _held(self, pid: str) -> Generator[tuple[Path, Contents]]:
        """The project's folder and contents, with nothing able to start on it or change it until
        the caller is done. Raises `Refused` while something uses it, and `UnknownProject`."""
        with (
            self.queue.holding(pid) as items,
            self.jobs.exclusive(pid) as job,
            self.burns.holding(pid) as burning,
            project_folders.LOCK,
        ):
            folder = self.store.folder(pid)
            if any(not item.state.finished for item in items):
                raise noticed(Refused, notices.DELETE_IN_BATCH())
            if job is not None:
                raise noticed(Refused, notices.DELETE_JOB_ACTIVE())
            if burning:
                raise noticed(Refused, notices.DELETE_BURNING())
            yield folder, contents(folder, self.store.recorded_video(pid), items)

    def ask(self, pid: str) -> Contents:
        with self._held(pid) as (_, found):
            return found

    def delete(self, pid: str, token: str) -> FilesInUse | None:
        """Delete the video's data, if it still holds what `ask` answered with `token`. Returns
        None when all of it is gone, else why some of it waits for the next start. Either way no
        list holds the video."""
        with self._held(pid) as (folder, found):
            if found.token != token:
                raise noticed(Refused, notices.DELETE_CHANGED())
            project_folders.mark_deleted(folder, found.video_path)
            self.queue.forget_project(pid)
            self.problems.forget(folder)
            try:
                project_folders.finish_deletion(folder)
            except FilesInUse as exc:
                log.warning("%s", exc)
                return exc
        return None
