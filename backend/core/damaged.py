"""State files that can no longer be read.

Such a file is renamed, never deleted, so the app can start and the person still has it. What was
moved is kept in `problems.json`, so that the window says it until the person has read it."""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import cast

from backend.core.notices import Notice, from_json, to_json
from backend.core.subtitle_io import write_text_file

log = logging.getLogger(__name__)

PROBLEMS_FILE = "problems.json"


def set_aside(path: Path, companions: tuple[str, ...] = ()) -> Path:
    """Rename `path` to a free name beside it and return that name. A file named `path` plus one
    of the suffixes `companions` follows under the new name plus the same suffix."""
    stem = f"{path.name}.damaged-{time.strftime('%Y%m%d-%H%M%S')}"
    moved, taken = path.with_name(stem), 1
    while moved.exists():
        taken += 1
        moved = path.with_name(f"{stem}-{taken}")
    for suffix in companions:
        companion = path.with_name(path.name + suffix)
        if companion.exists():
            companion.rename(moved.with_name(moved.name + suffix))
    path.rename(moved)
    return moved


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
            payload = {"problems": [to_json(problem) for problem in self._problems]}
            write_text_file(self._path, json.dumps(payload, indent=2))

    def dismiss(self) -> None:
        with self._lock:
            self._path.unlink(missing_ok=True)
            self._problems = []

    def _load(self) -> list[tuple[Notice, ...]]:
        try:
            raw: object = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            log.warning("%s was not used: %s", self._path, exc)
            return []
        stored = cast("dict[str, object]", raw).get("problems") if isinstance(raw, dict) else None
        if not isinstance(stored, list):
            return []
        return [found for found in map(from_json, cast("list[object]", stored)) if found]
