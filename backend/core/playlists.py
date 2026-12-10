"""Playlists: named, ordered lists of library videos that remember which one was watched last.

One JSON file in the user data folder holds every list, beside the projects and not inside any of
them, so a damaged file loses no video and a deleted project leaves the file readable. A list
names a video by its project id and keeps the video's path, so an entry whose project is gone can
still be shown by name. `PlaylistStore` is thread safe: the queue thread adds the videos it
finishes while the window edits.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

from backend.core.damaged import ProblemLog, set_aside
from backend.core.data_lock import DataFolderUnusable
from backend.core.jsontext import parse_json
from backend.core.notices import (
    PLAYLIST_NAME_TAKEN,
    PLAYLISTS_CANNOT_SET_ASIDE,
    PLAYLISTS_SET_ASIDE,
    UNKNOWN_PLAYLIST,
    noticed,
)
from backend.core.subtitle_io import write_text_file

log = logging.getLogger(__name__)

PLAYLISTS_FILE = "playlists.json"
VERSION = 1
NAME_LIMIT = 100


class UnknownPlaylist(LookupError):
    pass


class NameTaken(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Entry:
    project_id: str
    video_path: str
    queued_at_ms: int | None = None
    """When the queue item that put the video here was added. Videos that the queue finishes out of
    that order still stand in it, until the list is reordered by hand, which forgets it."""


@dataclass(frozen=True, slots=True)
class Playlist:
    id: str
    name: str
    created_at_ms: int
    entries: tuple[Entry, ...] = ()
    last: str | None = None
    """The project id of the video last opened from this list."""

    def has(self, project_id: str) -> bool:
        return any(e.project_id == project_id for e in self.entries)


def same_name(a: str, b: str) -> bool:
    return a.strip().casefold() == b.strip().casefold()


def appended(playlist: Playlist, entry: Entry) -> Playlist:
    """`playlist` with `entry` at its end, or as it is when it holds the video already."""
    if playlist.has(entry.project_id):
        return playlist
    return replace(playlist, entries=(*playlist.entries, entry))


def joined(playlist: Playlist, entry: Entry) -> Playlist:
    """`playlist` with a video the queue finished, before the first video that a later queue item
    put there and that nobody has placed by hand since, else at the end."""
    if playlist.has(entry.project_id) or entry.queued_at_ms is None:
        return appended(playlist, entry)
    key = entry.queued_at_ms
    at = next(
        (
            i
            for i, e in enumerate(playlist.entries)
            if e.queued_at_ms is not None and e.queued_at_ms > key
        ),
        len(playlist.entries),
    )
    entries = playlist.entries
    return replace(playlist, entries=(*entries[:at], entry, *entries[at:]))


def without(playlist: Playlist, project_id: str) -> Playlist:
    """`playlist` without the video. When it was the last one watched, the list names none."""
    kept = tuple(e for e in playlist.entries if e.project_id != project_id)
    last = None if playlist.last == project_id else playlist.last
    return replace(playlist, entries=kept, last=last)


def ordered(playlist: Playlist, project_ids: Sequence[str]) -> Playlist:
    """`playlist` with the listed videos first, in that order, and the others after them in the
    order they had. An id the list does not hold is passed over, so an order sent while the queue
    added a video loses neither. Every video is then placed by hand, so a video the queue finishes
    later stands after them all."""
    by_id = {e.project_id: replace(e, queued_at_ms=None) for e in playlist.entries}
    first = [by_id[p] for p in dict.fromkeys(project_ids) if p in by_id]
    named = {e.project_id for e in first}
    rest = [by_id[e.project_id] for e in playlist.entries if e.project_id not in named]
    return replace(playlist, entries=(*first, *rest))


def _entry(raw: object) -> Entry:
    o = cast("dict[str, Any]", raw)
    queued = o.get("queued_at_ms")
    if not isinstance(o["project_id"], str) or not isinstance(o["video_path"], str):
        raise TypeError("an entry names its video by two texts")
    if queued is not None and type(queued) is not int:
        raise TypeError("queued_at_ms is a whole number")
    return Entry(o["project_id"], o["video_path"], queued)


def _playlist(raw: object) -> Playlist:
    o = cast("dict[str, Any]", raw)
    entries = tuple(_entry(e) for e in cast("list[object]", o["entries"]))
    last, made = o.get("last"), o.get("created_at_ms", 0)
    if not isinstance(o["id"], str) or not isinstance(o["name"], str) or type(made) is not int:
        raise TypeError("a list has a text id and name")
    if last is not None and not isinstance(last, str):
        raise TypeError("last is a project id")
    return Playlist(o["id"], o["name"], made, entries, last)


def parse(text: str) -> tuple[Playlist, ...]:
    """Raises `ValueError` or `TypeError`, `KeyError`, `AttributeError` for a file that is not one
    this version wrote."""
    raw = cast("dict[str, Any]", parse_json(text))
    lists = tuple(_playlist(p) for p in cast("list[object]", raw["playlists"]))
    if len({p.id for p in lists}) != len(lists):
        raise ValueError("two lists have one id")
    return lists


def to_json(playlist: Playlist) -> dict[str, Any]:
    return {
        "id": playlist.id,
        "name": playlist.name,
        "created_at_ms": playlist.created_at_ms,
        "last": playlist.last,
        "entries": [
            {"project_id": e.project_id, "video_path": e.video_path}
            | ({} if e.queued_at_ms is None else {"queued_at_ms": e.queued_at_ms})
            for e in playlist.entries
        ],
    }


class PlaylistStore:
    def __init__(self, user_data: Path, problems: ProblemLog) -> None:
        self._path = user_data / PLAYLISTS_FILE
        self._lock = threading.Lock()
        self._lists = self._load(problems)

    def _load(self, problems: ProblemLog) -> tuple[Playlist, ...]:
        try:
            return parse(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return ()
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            try:
                moved = set_aside(self._path)
            except OSError as held:
                said = PLAYLISTS_CANNOT_SET_ASIDE(file=str(self._path), error=str(held))
                raise noticed(DataFolderUnusable, said) from held
            problems.add(
                PLAYLISTS_SET_ASIDE(file=str(self._path), moved=str(moved), error=str(exc))
            )
            return ()

    def all(self) -> tuple[Playlist, ...]:
        with self._lock:
            return self._lists

    def _change(self, change: Callable[[tuple[Playlist, ...]], tuple[Playlist, ...]]) -> None:
        """Apply `change` and write the file. When the file cannot be written nothing changes."""
        with self._lock:
            after = change(self._lists)
            if after == self._lists:
                return
            payload = {"version": VERSION, "playlists": [to_json(p) for p in after]}
            write_text_file(self._path, json.dumps(payload, ensure_ascii=False, indent=1))
            self._lists = after

    def _edit(
        self, list_id: str, edit: Callable[[Playlist], Playlist], name: str | None = None
    ) -> Playlist:
        """Change one list. A `name` no other list has is checked under the same lock."""

        def change(lists: tuple[Playlist, ...]) -> tuple[Playlist, ...]:
            if not any(p.id == list_id for p in lists):
                raise noticed(UnknownPlaylist, UNKNOWN_PLAYLIST(id=repr(list_id)))
            if name is not None:
                self._free(lists, name, list_id)
            return tuple(edit(p) if p.id == list_id else p for p in lists)

        self._change(change)
        return self.get(list_id)

    def get(self, list_id: str) -> Playlist:
        found = next((p for p in self.all() if p.id == list_id), None)
        if found is None:
            raise noticed(UnknownPlaylist, UNKNOWN_PLAYLIST(id=repr(list_id)))
        return found

    def _free(self, lists: Sequence[Playlist], name: str, list_id: str | None) -> None:
        if any(same_name(p.name, name) and p.id != list_id for p in lists):
            raise noticed(NameTaken, PLAYLIST_NAME_TAKEN(name=name.strip()))

    def create(self, name: str) -> Playlist:
        made = Playlist(uuid.uuid4().hex, name.strip(), time.time_ns() // 1_000_000)

        def change(lists: tuple[Playlist, ...]) -> tuple[Playlist, ...]:
            self._free(lists, name, None)
            return (*lists, made)

        self._change(change)
        return made

    def rename(self, list_id: str, name: str) -> Playlist:
        return self._edit(list_id, lambda p: replace(p, name=name.strip()), name)

    def delete(self, list_id: str) -> None:
        self.get(list_id)
        self._change(lambda lists: tuple(p for p in lists if p.id != list_id))

    def add(self, list_id: str, project_id: str, video_path: str) -> Playlist:
        return self._edit(list_id, lambda p: appended(p, Entry(project_id, video_path)))

    def remove(self, list_id: str, project_id: str) -> Playlist:
        return self._edit(list_id, lambda p: without(p, project_id))

    def reorder(self, list_id: str, project_ids: Sequence[str]) -> Playlist:
        return self._edit(list_id, lambda p: ordered(p, project_ids))

    def played(self, list_id: str, project_id: str) -> Playlist:
        """Remember `project_id` as the video last opened from the list, when the list holds it."""
        return self._edit(
            list_id, lambda p: replace(p, last=project_id) if p.has(project_id) else p
        )

    def finished(self, list_id: str, entry: Entry) -> None:
        """A queue item made the video it was to add to `list_id`. A list deleted since is no
        error: the video stays in the library."""
        try:
            self._edit(list_id, lambda p: joined(p, entry))
        except UnknownPlaylist:
            log.info("list %s is gone; %s stays in the library only", list_id, entry.video_path)

    def forget(self, project_id: str) -> None:
        """Take a video that is deleted from the library out of every list."""
        self._change(lambda lists: tuple(without(p, project_id) for p in lists))
