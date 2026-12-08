"""State files that can no longer be read.

Such a file is renamed, never deleted, so the app can start and the person still has it. What was
moved is kept in `problems.json`, so that the window says it until the person has read it."""

from __future__ import annotations

import json
import logging
import shutil
import threading
import time
from pathlib import Path
from typing import cast

from backend.core.jsontext import parse_json
from backend.core.notices import Notice, from_json, to_json
from backend.core.subtitle_io import write_text_file

log = logging.getLogger(__name__)

PROBLEMS_FILE = "problems.json"


def _free_name(path: Path) -> Path:
    stem = f"{path.name}.damaged-{time.strftime('%Y%m%d-%H%M%S')}"
    free, taken = path.with_name(stem), 1
    while free.exists():
        taken += 1
        free = path.with_name(f"{stem}-{taken}")
    return free


def set_aside(path: Path, companions: tuple[str, ...] = ()) -> Path:
    """Rename `path` to a free name beside it and return that name. A file named `path` plus one
    of the suffixes `companions` follows under the new name plus the same suffix. `path` goes
    first, and when any of them cannot move, none stays moved and the `OSError` is raised."""
    moved = _free_name(path)
    done = [(path.rename(moved), path)]
    try:
        for suffix in companions:
            companion = path.with_name(path.name + suffix)
            if companion.exists():
                done.append((companion.rename(moved.with_name(moved.name + suffix)), companion))
    except OSError:
        for now, before in reversed(done):
            now.rename(before)
        raise
    return moved


def was_set_aside(path: Path) -> bool:
    """Whether a file at `path` was ever moved or copied out of the way as damaged."""
    return any(path.parent.glob(f"{path.name}.damaged-*"))


def copy_aside(path: Path) -> Path:
    """Copy `path` to a free name beside it and return that name, for a file whose content the
    caller is about to replace."""
    copy = _free_name(path)
    shutil.copyfile(path, copy)
    return copy


class ProblemLog:
    """What went wrong with the data folder that the person has not dismissed. Each problem is a
    notice and the notices it quotes, outermost first."""

    def __init__(self, user_data: Path) -> None:
        self._path = user_data / PROBLEMS_FILE
        self._lock = threading.Lock()
        self._problems = self._load()

    def all(self) -> list[tuple[Notice, ...]]:
        with self._lock:
            return list(self._problems)

    def add(self, said: Notice, *quoted: Notice) -> None:
        log.warning("%s", said.message)
        with self._lock:
            self._problems.append((said, *quoted))
            self._save()

    def forget(self, folder: Path) -> None:
        """Drop the problems that are about `folder`, or about what lies in it or beside it under
        its name."""
        inside = tuple(f"{folder}{after}" for after in ("\\", "/", "."))

        def about(value: object) -> bool:
            return isinstance(value, str) and (value == str(folder) or value.startswith(inside))

        with self._lock:
            kept = [
                problem
                for problem in self._problems
                if not any(about(value) for said in problem for value in said.params.values())
            ]
            if len(kept) == len(self._problems):
                return
            self._problems = kept
            self._save()

    def _save(self) -> None:
        """Write the list as far as the system allows. A full disk must neither stop a start nor
        fail the work that a problem is only about."""
        payload = {"problems": [to_json(problem) for problem in self._problems]}
        try:
            write_text_file(self._path, json.dumps(payload, indent=2))
        except OSError:
            log.warning("%s was not written", self._path, exc_info=True)

    def dismiss(self) -> None:
        with self._lock:
            self._path.unlink(missing_ok=True)
            self._problems = []

    def _load(self) -> list[tuple[Notice, ...]]:
        try:
            raw = parse_json(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            log.warning("%s was not used: %s", self._path, exc)
            return []
        stored = cast("dict[str, object]", raw).get("problems") if isinstance(raw, dict) else None
        if not isinstance(stored, list):
            return []
        return [found for found in map(from_json, cast("list[object]", stored)) if found]
