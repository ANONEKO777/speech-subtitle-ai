"""The files of a project that recognising one part again changes, swapped in all at once, and the
one set of them it replaced, kept for an undo.

All of it lives in folders inside the live project, so a whole rerun or its backup carries it
along and leaves the other's alone.

- `redo.next`: the new files being built. Nothing reads them, and a later call removes them.
- `redo.undo-next`: the live files the new ones are to replace, copied while the new set is built.
- `redo.apply`: the new set once it is whole. Renaming `redo.next` to it is the one step that
  decides the change happens: from then on every call finishes it. Only when a file of the
  project stays locked, so that the new set cannot be written in, are the files of
  `redo.undo-next` put back and the change dropped.
- `redo.previous`: the files the last change replaced, and `redo.json`, what that change was.
- `redo.restore`: that set on its way back in. Renaming `redo.previous` to it decides an undo.

A name the change removes, or one that was not there before it, is listed in `redo.json` and has no
file, so applying a set also removes what it lacks. `redo.json` of `redo.previous` also holds a
digest of each file the change left, and of the files it was told to watch, so an undo is
offered only while the project is as the change left it. `settle` finishes or drops whatever a
stopped call left, from which folders exist, and a second call changes nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
from collections.abc import Callable, Collection, Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from backend.core.subtitle_io import (
    read_text_file,
    rename_with_retry,
    write_bytes_file,
    write_text_file,
)

_JUNCTION_TAG = 0xA0000003
NEXT = "redo.next"
UNDO_NEXT = "redo.undo-next"
APPLY = "redo.apply"
PREVIOUS = "redo.previous"
RESTORE = "redo.restore"
FOLDERS = (NEXT, UNDO_NEXT, APPLY, PREVIOUS, RESTORE)
MARKER = "redo.json"


@dataclass(frozen=True, slots=True)
class Undo:
    """What the change that `redo.previous` can undo was."""

    start_ms: int
    end_ms: int
    made_at_ms: int


def _is_link(path: Path) -> bool:
    try:
        found = os.lstat(path)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(found.st_mode) or getattr(found, "st_reparse_tag", 0) == _JUNCTION_TAG


def _writable_then_retry(remove: Callable[[str], object], path: str, _: object) -> None:
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    remove(path)


def _remove(folder: Path) -> None:
    """Remove one of these folders. A link in its place is removed and never followed."""
    if _is_link(folder):
        folder.unlink()
    elif folder.exists():
        shutil.rmtree(folder, onerror=_writable_then_retry)


def _read_marker(folder: Path) -> dict[str, Any]:
    try:
        raw: Any = json.loads(read_text_file(folder / MARKER))
    except (OSError, ValueError):
        return {}
    return cast("dict[str, Any]", raw) if isinstance(raw, dict) else {}


def _names(marker: Mapping[str, Any]) -> list[str]:
    names = marker.get("names")
    if not isinstance(names, list):
        return []
    return [n for n in cast("list[object]", names) if isinstance(n, str) and n == Path(n).name]


def _write_set(folder: Path, names: Collection[str], about: Mapping[str, Any]) -> None:
    write_text_file(folder / MARKER, json.dumps({**about, "names": sorted(names)}) + "\n")


def _copy_in(set_folder: Path, live: Path) -> None:
    """Make the named files of `live` what `set_folder` holds: copied when it has one, removed when
    it has none. A file that already holds it is not written, so a file another program keeps
    open stops a second call only when it has to change. Running it again gives the same files."""
    for name in _names(_read_marker(set_folder)):
        held = set_folder / name
        if not held.is_file():
            (live / name).unlink(missing_ok=True)
        elif (data := held.read_bytes()) != _bytes_or_none(live / name):
            write_bytes_file(live / name, data)


def _bytes_or_none(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def begin(live: Path) -> Path:
    """An empty `redo.next` to build the new files in, after whatever an earlier call left is
    finished or dropped."""
    settle(live)
    staging = live / NEXT
    _remove(staging)
    staging.mkdir()
    return staging


def stage(live: Path, names: Collection[str]) -> Path:
    """`begin`, with the live files of `names` copied in to be changed there."""
    staging = begin(live)
    for name in names:
        if (live / name).is_file():
            shutil.copyfile(live / name, staging / name)
    return staging


def _digest(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _digests(live: Path, names: Collection[str]) -> dict[str, str | None]:
    return {name: _digest(live / name) for name in sorted(names)}


def commit(live: Path, names: Collection[str], undo: Undo, watched: Collection[str] = ()) -> None:
    """Make the files of `names` in the live project what `redo.next` holds, and keep the ones
    they replace as the set an undo puts back, in place of the last one. The undo lasts while
    `names` and `watched` stay as this change leaves them."""
    staging, keep = live / NEXT, live / UNDO_NEXT
    left = {**_digests(live, watched), **_digests(staging, names)}
    _remove(keep)
    keep.mkdir()
    for name in names:
        if (live / name).is_file():
            shutil.copyfile(live / name, keep / name)
    _write_set(
        keep,
        names,
        {
            "start_ms": undo.start_ms,
            "end_ms": undo.end_ms,
            "made_at_ms": undo.made_at_ms,
            "left": left,
        },
    )
    _write_set(staging, names, {})
    rename_with_retry(staging, live / APPLY)
    if (refused := _apply_or_put_back(live)) is not None:
        raise refused


def _apply_or_put_back(live: Path) -> OSError | None:
    """Finish the decided change, trying twice. When its files still cannot be written, put back
    the ones it replaced and drop it, and return why. Either way every file is from one set. Raises
    `OSError` when the files can be neither written nor put back, and `redo.apply` stays for the
    next call."""
    try:
        _finish_apply(live)
        return None
    except OSError:
        pass
    try:
        _finish_apply(live)
        return None
    except OSError as exc:
        if not (live / UNDO_NEXT).is_dir():
            raise
        refused = exc
    _copy_in(live / UNDO_NEXT, live)
    _remove(live / NEXT)
    rename_with_retry(live / APPLY, live / NEXT)
    _drop_undecided(live)
    return refused


def _drop_undecided(live: Path) -> None:
    for name in (NEXT, UNDO_NEXT):
        with suppress(OSError):
            _remove(live / name)


def _finish_apply(live: Path) -> None:
    applying = live / APPLY
    _copy_in(applying, live)
    keep = live / UNDO_NEXT
    if keep.is_dir():
        _remove(live / PREVIOUS)
        rename_with_retry(keep, live / PREVIOUS)
    _remove(applying)


def _finish_restore(live: Path) -> None:
    restoring = live / RESTORE
    _copy_in(restoring, live)
    _remove(restoring)


def settle(live: Path) -> None:
    """Finish a change or an undo that was decided, and drop one that was not. A change whose
    files cannot be written is put back instead. Raises `OSError` when neither can be done."""
    if (live / APPLY).is_dir():
        _apply_or_put_back(live)
    if (live / RESTORE).is_dir():
        _finish_restore(live)
    _drop_undecided(live)


def _unchanged(live: Path, left: object) -> bool:
    if not isinstance(left, dict):
        return False
    digests = cast("dict[object, object]", left)
    return all(
        isinstance(name, str) and name == Path(name).name and _digest(live / name) == digest
        for name, digest in digests.items()
    )


def last(live: Path) -> Undo | None:
    """The change an undo would take back, or None, also once the files it changed or watched
    were changed again."""
    marker = _read_marker(live / PREVIOUS)
    values = [marker.get(key) for key in ("start_ms", "end_ms", "made_at_ms")]
    if not all(type(v) is int for v in values) or not _unchanged(live, marker.get("left")):
        return None
    start, end, made = cast("list[int]", values)
    return Undo(start, end, made)


def undo(live: Path) -> Undo | None:
    """Put back the files the last change replaced, once. None when there is nothing to put back,
    as after an earlier undo."""
    settle(live)
    done = last(live)
    if done is None:
        return None
    rename_with_retry(live / PREVIOUS, live / RESTORE)
    _finish_restore(live)
    return done
