"""The folders a project can have beside its live one, and the only code that moves them.

All of them sit directly under the projects root, and nothing that lists projects sees them.

- `<id>`: the live project.
- `<id>.rerun`: new results being built. Nothing serves them, and a later rerun resumes or
  removes them.
- `<id>.ready`: such results once they are whole. They are to be swapped in.
- `<id>.previous`: the one backup, a live project that was swapped out.
- `<id>.restore`: the backup on its way back to being the live project.
- `<id>.discard`: an older backup, removed once the swap that replaces it has succeeded.
- `<id>.delete`: a file, not a folder. The person deleted the project: it is gone from every list,
  and `finish_deletion` removes what is left of it, however often it has to be called.

A swap renames `previous` to `discard`, the live folder to `previous`, then the incoming folder
to the live name. Putting the backup back first renames `previous` to `restore`, which is then the
incoming folder, so the live project becomes the backup. Each is one rename, so which folders
exist says where a swap stopped, and `settle` goes on from there. No file of a project is ever
written over by a swap, apart from the watching state it carries to the incoming folder.

A deletion removes the files the app writes and no other file, so what a person saved into one of
these folders stays. A folder beside the live one that keeps such a file is renamed to
`<name>.kept-<n>`, which nothing reads.

A person may have moved a project folder elsewhere and left a link or a junction in its place, so
`previous`, `restore` and `discard` can each be one. Nothing is ever removed through a link: only
the link goes. This code makes `rerun` and `ready` itself, so a link of either name is not one of
its folders and is removed as soon as it is seen.
"""

from __future__ import annotations

import json
import logging
import os
import re
import stat
import threading
from contextlib import suppress
from dataclasses import astuple, dataclass
from functools import cache
from pathlib import Path

from backend.core import cue_edits, cue_failures, notices, redo_files, term_fix, term_lists
from backend.core.audio import partial_name
from backend.core.languages import LANGUAGES
from backend.core.notices import noticed
from backend.core.pipeline import LLM_LOG, PROJECT_JSON, File, translate_draft
from backend.core.playback import PLAYBACK_JSON
from backend.core.source_langs import SOURCES
from backend.core.subtitle_io import (
    is_disk_full,
    rename_with_retry,
    write_bytes_file,
    write_text_file,
)

log = logging.getLogger(__name__)

RERUN_JSON = "rerun.json"
"""In `<id>.rerun`, what a rerun needs to know to resume it. A swap removes it."""

THUMB = "thumb.jpg"

LOCK = threading.RLock()
"""Held while folders move, and by whatever must not see a project between two renames."""

_BESIDE = re.compile(r"([0-9a-f]{16})\.(?:rerun|ready|previous|restore|discard|delete)")
_MARKER = re.compile(r"([0-9a-f]{16})\.delete")
_WRITING = re.compile(r"\.(?P<name>.+)\.[0-9a-f]{32}\.tmp")
_SET_ASIDE = re.compile(r"(?P<name>.+)\.damaged-\d{8}-\d{6}(?:-\d+)?")
_HALF_THUMB = re.compile(r"\.vst-[0-9a-f]{12}\.tmp\.jpg")
_SYSTEM_CACHES = (".DS_Store", "Thumbs.db")
_JUNCTION_TAG = 0xA0000003


class FilesInUse(Exception):
    """A swap, or the moving or removing of a project folder, failed."""


@dataclass(frozen=True, slots=True)
class Folders:
    live: Path

    def _beside(self, suffix: str) -> Path:
        return self.live.with_name(f"{self.live.name}.{suffix}")

    @property
    def staging(self) -> Path:
        return self._beside("rerun")

    @property
    def ready(self) -> Path:
        return self._beside("ready")

    @property
    def previous(self) -> Path:
        return self._beside("previous")

    @property
    def restore(self) -> Path:
        return self._beside("restore")

    @property
    def discard(self) -> Path:
        return self._beside("discard")

    @property
    def deletion(self) -> Path:
        return self._beside("delete")

    @property
    def all(self) -> tuple[Path, ...]:
        """Every folder the project can have, the live one last."""
        return (self.staging, self.ready, self.previous, self.restore, self.discard, self.live)


def _in_use(folder: Path, exc: OSError) -> FilesInUse:
    if is_disk_full(exc):
        return noticed(FilesInUse, notices.RERUN_SWAP_NO_SPACE(error=str(exc)))
    said = notices.RERUN_FILES_IN_USE(folder=str(folder), error=str(exc))
    return noticed(FilesInUse, said)


def is_link(path: Path) -> bool:
    """Whether `path` is a symlink or a junction, wherever it leads and even if nowhere."""
    try:
        found = os.lstat(path)
    except FileNotFoundError:
        return False
    junction = getattr(found, "st_reparse_tag", 0) == _JUNCTION_TAG
    return junction or stat.S_ISLNK(found.st_mode)


def _remove_link(link: Path) -> None:
    log.warning("removing the link %s and leaving what it leads to, %s", link, os.readlink(link))
    link.unlink()


def _make_writable(path: Path) -> None:
    """Clear the read-only mark of a file or folder that is about to be removed or replaced. A
    link is left alone, and so is what it leads to."""
    if is_link(path):
        return
    with suppress(FileNotFoundError):
        mode = os.lstat(path).st_mode
        if not mode & stat.S_IWRITE:
            path.chmod(mode | stat.S_IWRITE)


def _remove_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except PermissionError:
        _make_writable(path)
        path.unlink(missing_ok=True)


def _remove_folder(folder: Path) -> None:
    """Remove an empty folder, read-only or not. One that is not empty stays and raises."""
    try:
        folder.rmdir()
    except PermissionError:
        _make_writable(folder)
        folder.rmdir()


def _remove_tree(folder: Path) -> None:
    """Remove `folder` with all it holds, read-only or not. A link, `folder` itself or one inside
    it, is removed and never followed. What cannot be removed keeps nothing else from going, and
    the first refusal is raised at the end."""
    if is_link(folder):
        _remove_link(folder)
        return
    try:
        with os.scandir(folder) as found:
            entries = list(found)
    except FileNotFoundError:
        return
    refused: OSError | None = None
    for entry in entries:
        path = Path(entry.path)
        try:
            if is_link(path) or entry.is_dir(follow_symlinks=False):
                _remove_tree(path)
            else:
                _remove_file(path)
        except OSError as exc:
            refused = refused or exc
    if refused is not None:
        raise refused
    _remove_folder(folder)


def _remove_linked_results(folders: Folders) -> None:
    for path in (folders.staging, folders.ready):
        if is_link(path):
            _remove_link(path)


def remove(folder: Path) -> None:
    """Delete a folder that nothing needs, or raise `FilesInUse` when part of it stays."""
    try:
        _remove_tree(folder)
    except OSError as exc:
        raise _in_use(folder, exc) from exc


def commit(folders: Folders) -> None:
    """Mark the staged results as whole. The caller or the next `settle` swaps them in, unless
    `hold_back` sets them aside first."""
    with LOCK:
        try:
            rename_with_retry(folders.staging, folders.ready)
        except OSError as exc:
            raise _in_use(folders.staging, exc) from exc


def swap_in(folders: Folders) -> None:
    """Make the ready results the live project, and the live project the backup. Raises
    `FilesInUse` with the results still ready, and the live project and the backup put back as far
    as the system allows."""
    with LOCK:
        _swap(folders, folders.ready)


def put_back(folders: Folders) -> None:
    """Make the backup the live project, and the live project the backup. Raises `FilesInUse` with
    both put back as far as the system allows. A call that is cut off after its first rename is
    finished by the next `settle`."""
    with LOCK:
        try:
            rename_with_retry(folders.previous, folders.restore)
        except OSError as exc:
            raise _in_use(folders.previous, exc) from exc
        _swap(folders, folders.restore)


def _swap(folders: Folders, incoming: Path) -> None:
    live, previous, discard = folders.live, folders.previous, folders.discard
    try:
        if live.exists():
            _carry_over(live, incoming)
            if os.path.lexists(previous):
                _remove_tree(discard)
                rename_with_retry(previous, discard)
            rename_with_retry(live, previous)
        rename_with_retry(incoming, live)
    except OSError as exc:
        _undo(folders)
        raise _in_use(live, exc) from exc
    _tidy(folders)


def _carry_over(live: Path, incoming: Path) -> None:
    """Where the person stopped, the subtitle offset, what they dismissed and the term lists they
    turned on stay with the video. The thumbnail is not carried: it is made again from the video,
    which may have changed."""
    for name in (PLAYBACK_JSON, term_lists.CHOICE_FILE):
        state = live / name
        if state.is_file():
            _make_writable(incoming / name)
            write_bytes_file(incoming / name, state.read_bytes())


def _undo(folders: Folders) -> None:
    """Put the folders of a swap that stopped back as they were before it. What cannot be moved
    stays for the next `settle`."""
    try:
        if not folders.live.exists() and folders.previous.exists():
            rename_with_retry(folders.previous, folders.live)
        _keep_backup(folders)
    except OSError:
        log.warning("a stopped swap of %s was not undone", folders.live, exc_info=True)


def _keep_backup(folders: Folders) -> None:
    """A swap that did not happen must not cost the backup it moved aside, whether that one was on
    its way back in or an older one on its way out."""
    for aside in (folders.restore, folders.discard):
        if os.path.lexists(aside) and not os.path.lexists(folders.previous):
            rename_with_retry(aside, folders.previous)


def _tidy(folders: Folders) -> None:
    """Remove what a finished swap no longer needs: the older backup, and the files of the new
    backup that a translated project never reads again. What stays is removed by a later call."""
    if folders.previous.exists():
        with suppress(OSError):
            _remove_tree(folders.discard)
        if not is_link(folders.previous):
            for name in (File.AUDIO.value, LLM_LOG):
                with suppress(OSError):
                    _remove_file(folders.previous / name)
    with suppress(OSError):
        _remove_file(folders.live / RERUN_JSON)


def settle(live: Path) -> None:
    """Finish or undo what an interrupted swap left. It decides only from which folders exist, so
    a second call changes nothing. Raises `FilesInUse` when it cannot."""
    folders = Folders(live)
    video = look_up(_marked_video(folders.deletion))
    with LOCK:
        if is_being_deleted(live):
            finish_deletion(live, video)
            return
        try:
            _remove_linked_results(folders)
        except OSError as exc:
            raise _in_use(live, exc) from exc
        for incoming in (folders.restore, folders.ready):
            if incoming.is_dir():
                _swap(folders, incoming)
                return
        try:
            if not live.exists() and folders.previous.is_dir():
                rename_with_retry(folders.previous, live)
            if live.exists():
                _keep_backup(folders)
                _tidy(folders)
        except OSError as exc:
            raise _in_use(live, exc) from exc


def hold_back(live: Path) -> None:
    """The person goes on with the live project, so nothing that is not yet in is swapped in on its
    own. Ready results stay for the next rerun to take up, and a backup on its way back is the
    backup again."""
    folders = Folders(live)
    with LOCK:
        try:
            _remove_linked_results(folders)
            if folders.ready.is_dir():
                _remove_tree(folders.staging)
                rename_with_retry(folders.ready, folders.staging)
            _keep_backup(folders)
        except OSError as exc:
            raise _in_use(live, exc) from exc


def claim(live: Path) -> None:
    """Make the live folder safe to change. When there is no live project, finish the swap that
    stopped, so that no run starts an empty project in its place. Else hold back a swap that did
    not happen, and finish or drop a part recognised again that stopped (`redo_files`)."""
    with LOCK:
        if (live / PROJECT_JSON).is_file():
            hold_back(live)
            settle_redo(live)
        else:
            settle(live)


def settle_redo(live: Path) -> None:
    """Finish or drop a part recognised again that stopped (`redo_files`), so that the subtitles of
    every language are from one set before anything reads them. Raises `FilesInUse` when a file
    stays locked."""
    with LOCK:
        try:
            redo_files.settle(live)
        except OSError as exc:
            raise _in_use(live, exc) from exc


@cache
def _app_files() -> frozenset[str]:
    """The name of every file the app keeps in a project folder."""
    names = {PROJECT_JSON, LLM_LOG, RERUN_JSON, PLAYBACK_JSON, THUMB, partial_name(File.AUDIO)}
    names.add(term_lists.CHOICE_FILE)
    names.update(f.value for f in File)
    for lang in LANGUAGES.values():
        names.update(astuple(lang.files))
        names.update(
            (
                translate_draft(lang),
                cue_failures.failures_file(lang),
                cue_edits.edits_file(lang),
                term_fix.fixes_file(lang),
            )
        )
    for source in SOURCES.values():
        names.update(astuple(source.files))
    return frozenset(names)


def _is_app_name(name: str) -> bool:
    if name in _app_files() or name in _SYSTEM_CACHES or _HALF_THUMB.fullmatch(name):
        return True
    made_from = (pattern.fullmatch(name) for pattern in (_WRITING, _SET_ASIDE))
    return any(match and match["name"] in _app_files() for match in made_from)


@dataclass(frozen=True, slots=True)
class Video:
    """The video of a project as the system answered for it, once. A video on a share that is
    gone takes long to answer, so `look_up` is called before any lock and never under one."""

    path: str | None = None
    found: os.stat_result | None = None

    @property
    def is_file(self) -> bool:
        return self.found is not None and stat.S_ISREG(self.found.st_mode)


def look_up(path: str | None) -> Video:
    if path is None:
        return Video()
    try:
        return Video(path, os.stat(path))
    except (OSError, ValueError):
        return Video(path)


def _is_the_video(path: Path, video: Video) -> bool:
    if video.found is None:
        return False
    try:
        return os.path.samestat(os.stat(path), video.found)
    except (OSError, ValueError):
        return False


def _is_redo_folder(path: Path) -> bool:
    return path.name in redo_files.FOLDERS and path.is_dir() and not is_link(path)


def _goes_with_the_project(path: Path, video: Video) -> bool:
    """Whether a deletion removes `path`: a file or link under a name the app writes, that is not
    the video of the project, or a folder of a part recognised again."""
    if _is_redo_folder(path):
        return True
    if not _is_app_name(path.name) or (path.is_dir() and not is_link(path)):
        return False
    return not _is_the_video(path, video)


def _entries(folder: Path) -> list[Path]:
    """What is in `folder`, which may be absent or be no folder."""
    try:
        with os.scandir(folder) as found:
            return [Path(entry.path) for entry in found]
    except (FileNotFoundError, NotADirectoryError):
        return []


def files_that_stay(live: Path, video: Video) -> list[Path]:
    """What a deletion of the project would leave where it is."""
    return [
        path
        for folder in Folders(live).all
        if not is_link(folder)
        for path in _entries(folder)
        if not _goes_with_the_project(path, video)
    ]


def set_aside_copies(folder: Path) -> int:
    """How many copies of damaged files of the app a deletion would remove from `folder`."""
    return sum(
        bool(_SET_ASIDE.fullmatch(path.name)) and _goes_with_the_project(path, Video())
        for path in _entries(folder)
    )


def is_being_deleted(live: Path) -> bool:
    return Folders(live).deletion.is_file()


def being_deleted(root: Path) -> list[str]:
    """The ids of the projects under `root` whose deletion has not finished."""
    if not root.is_dir():
        return []
    found = (_MARKER.fullmatch(path.name) for path in root.iterdir() if path.is_file())
    return sorted(match.group(1) for match in found if match)


def mark_deleted(live: Path, video: str | None) -> None:
    """The one step that deletes a project: from here on no list holds it. The marker keeps the
    video's path, so that a later `finish_deletion` knows it after the record is gone."""
    write_text_file(Folders(live).deletion, json.dumps({"video": video}) + "\n")


def _marked_video(marker: Path) -> str | None:
    try:
        video = json.loads(marker.read_text(encoding="utf-8"))["video"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return video if isinstance(video, str) else None


def _remove_app_files(folder: Path, video: Video) -> None:
    """Remove what the app wrote into `folder`, and the folder when that leaves it empty."""
    if is_link(folder):
        _remove_link(folder)
        return
    if not folder.is_dir():
        return
    for path in _entries(folder):
        if _is_redo_folder(path):
            _remove_tree(path)
        elif _goes_with_the_project(path, video):
            _remove_file(path)
    if not _entries(folder):
        _remove_folder(folder)


def _set_apart(folder: Path) -> None:
    """Rename a folder beside a deleted project, so that nothing takes it for results of a rerun
    or for a backup."""
    number = 1
    while os.path.lexists(apart := folder.with_name(f"{folder.name}.kept-{number}")):
        number += 1
    rename_with_retry(folder, apart)


def unfinished(live: Path, exc: Exception) -> FilesInUse:
    """Why something of a deleted project waits for the next start."""
    return noticed(FilesInUse, notices.DELETE_UNFINISHED(folder=str(live), error=str(exc)))


def finish_deletion(live: Path, video: Video) -> None:
    """Remove the app's own files of a project that `mark_deleted` deleted, and then the marker.
    No link is followed. Raises `FilesInUse` when a file stays that should go, with the marker
    still there for the next call. `video` was looked up for the path the marker is to hold."""
    folders = Folders(live)
    with LOCK:
        marked = _marked_video(folders.deletion)
        if video.path != marked:
            video = look_up(marked)
        try:
            for folder in folders.all:
                _remove_app_files(folder, video)
                if folder != live and folder.is_dir():
                    _set_apart(folder)
            _remove_file(folders.deletion)
        except OSError as exc:
            raise unfinished(live, exc) from exc


def recover(root: Path, leave: frozenset[str] = frozenset()) -> list[FilesInUse]:
    """`settle` every project under `root` that has a folder beside it or a deletion to finish,
    except those in `leave`, and return what could not be finished."""
    if not root.is_dir():
        return []
    found = (
        _BESIDE.fullmatch(path.name)
        for path in root.iterdir()
        if path.is_dir() or _MARKER.fullmatch(path.name)
    )
    failed: list[FilesInUse] = []
    for pid in sorted({match.group(1) for match in found if match} - leave):
        try:
            settle(root / pid)
        except FilesInUse as exc:
            log.warning("%s", exc)
            failed.append(exc)
    return failed
