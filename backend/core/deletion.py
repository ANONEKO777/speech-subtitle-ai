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
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from backend.core import cue_edits, notices, project_folders, rerecognize
from backend.core.damaged import ProblemLog
from backend.core.jobs import JobBook
from backend.core.languages import LANGUAGES
from backend.core.model import FormatError, Project
from backend.core.notices import noticed
from backend.core.pipeline import PROJECT_JSON, finished_languages, translate_draft
from backend.core.playlists import PlaylistStore
from backend.core.project_folders import FilesInUse, Folders, Video, is_link
from backend.core.projects import ProjectStore
from backend.core.queue_runner import QueueRunner
from backend.core.queue_store import QueueItem
from backend.core.render import BurnBook
from backend.core.source_langs import SOURCES, get_source
from backend.core.subtitle_io import parse_project, read_text_file

log = logging.getLogger(__name__)


class Refused(Exception):
    """Nothing was deleted. The notice says why."""


@dataclass(frozen=True, slots=True)
class Backup:
    """The earlier results that running recognition again left. Unknown fields are empty."""

    made_at_ms: int
    langs: tuple[str, ...]
    edited_lines: int
    unreadable_edits: bool


@dataclass(frozen=True, slots=True)
class Contents:
    """What a deletion of one video would lose, and what it would leave. `readable` is whether
    the record could be used: when not, the rest is read from the file names. A data folder that
    is a link keeps what it holds, so none of that counts as lost."""

    video_path: str | None
    video_exists: bool
    readable: bool
    subtitle_langs: tuple[str, ...]
    transcript: bool
    """Recognised speech, with or without a translation."""
    edited_lines: int
    unreadable_edits: bool
    summary_langs: tuple[str, ...]
    unfinished_langs: tuple[str, ...]
    """The languages with a translation that did not finish."""
    set_aside: int
    """Copies of damaged files that the app put aside."""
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
    """The backup, also one that an interrupted swap left under another name."""
    for folder in (folders.previous, folders.restore, folders.discard):
        if is_link(folder) or not folder.is_dir():
            continue
        try:
            made = rerecognize.backup_in(folder)
        except (OSError, ValueError):
            made = None
        edited, unreadable = _edited(folder)
        if made is None:
            return Backup(0, (), edited, unreadable)
        return Backup(made.made_at_ms, made.langs, edited, unreadable)
    return None


@dataclass(frozen=True, slots=True)
class _Live:
    """What the live folder holds."""

    subtitle_langs: tuple[str, ...] = ()
    transcript: bool = False
    edited_lines: int = 0
    unreadable_edits: bool = False
    summary_langs: tuple[str, ...] = ()
    unfinished_langs: tuple[str, ...] = ()


def _unfinished(folder: Path, project: Project | None, finished: list[str]) -> tuple[str, ...]:
    """The languages with a draft, or with a translated file that is not finished. The file of
    one language can also be the transcript of a talk in it, which is not a translation."""
    started = None if project is None else project.languages()
    said = {source.files.subs for source in SOURCES.values()}
    if project is not None:
        said = {get_source(project.source_lang).files.subs}
    found: list[str] = []
    for code, lang in LANGUAGES.items():
        partial = (
            code not in finished
            and (started is None or code in started)
            and lang.files.subs not in said
            and (folder / lang.files.subs).is_file()
        )
        if partial or (folder / translate_draft(lang)).is_file():
            found.append(code)
    return tuple(found)


def _live(folder: Path, project: Project | None) -> _Live:
    if project is None:
        # Only a finished translation is exported as `.ass`.
        langs = [c for c, lang in LANGUAGES.items() if (folder / lang.files.ass).is_file()]
    else:
        langs = finished_languages(project, folder)
    edited, unreadable = _edited(folder)
    return _Live(
        subtitle_langs=tuple(langs),
        transcript=any((folder / source.files.subs).is_file() for source in SOURCES.values()),
        edited_lines=edited,
        unreadable_edits=unreadable,
        summary_langs=tuple(
            c for c, lang in LANGUAGES.items() if (folder / lang.files.summary).is_file()
        ),
        unfinished_langs=_unfinished(folder, project, langs),
    )


def _lost_with(backup: Backup | None, stays: _Live) -> Backup | None:
    """`backup` without the languages that a linked data folder holds too, which stays."""
    if backup is None:
        return None
    return replace(backup, langs=tuple(c for c in backup.langs if c not in stays.subtitle_langs))


def contents(folder: Path, video: Video, items: list[QueueItem]) -> Contents:
    folders = Folders(folder)
    project = _record(folder)
    linked = is_link(folder)
    live = _Live() if linked else _live(folder, project)
    backup = _backup(folders)
    if linked:
        backup = _lost_with(backup, _live(folder, project))
    removed = [path for path in folders.all if not is_link(path)]
    return Contents(
        video_path=video.path,
        video_exists=video.is_file,
        readable=project is not None,
        **asdict(live),
        set_aside=sum(project_folders.set_aside_copies(path) for path in removed),
        backup=backup,
        pending_rerun=any(
            path.is_dir() and not is_link(path) for path in (folders.staging, folders.ready)
        ),
        batch_rows=len(items),
        kept=tuple(sorted(str(p) for p in project_folders.files_that_stay(folder, video))),
        linked_to=os.readlink(folder).removeprefix("\\\\?\\") if linked else None,
    )


@dataclass(frozen=True, slots=True)
class Library:
    """Everything that holds something of a video."""

    store: ProjectStore
    jobs: JobBook
    queue: QueueRunner
    burns: BurnBook
    problems: ProblemLog
    playlists: PlaylistStore

    @contextmanager
    def _held(self, pid: str) -> Generator[tuple[Path, Video, Contents]]:
        """The project's folder, video and contents, with nothing able to start on it or change it
        until the caller is done. Raises `Refused` while something uses it, and
        `UnknownProject`."""
        video = project_folders.look_up(self.store.recorded_video(pid))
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
            yield folder, video, contents(folder, video, items)

    def ask(self, pid: str) -> Contents:
        with self._held(pid) as (_, _, found):
            return found

    def delete(self, pid: str, token: str) -> FilesInUse | None:
        """Delete the video's data, if it still holds what `ask` answered with `token`. Returns
        None when all of it is gone, else why some of it waits for the next start. Either way no
        list holds the video."""
        with self._held(pid) as (folder, video, found):
            if found.token != token:
                raise noticed(Refused, notices.DELETE_CHANGED())
            project_folders.mark_deleted(folder, found.video_path)
            # The video is gone from here on, so a failure below is never "nothing was done".
            try:
                self.queue.forget_project(pid)
                self.playlists.forget(pid)
                self.problems.forget(folder)
                project_folders.finish_deletion(folder, video)
            except FilesInUse as exc:
                log.warning("%s", exc)
                return exc
            except (OSError, sqlite3.Error) as exc:
                log.warning("the deletion of %s waits for the next start", folder, exc_info=True)
                return project_folders.unfinished(folder, exc)
        return None
