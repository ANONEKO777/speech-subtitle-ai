"""The work queue on disk.

One SQLite file holds the items, the queue settings and the step timings the ETA is made from.
SQLite and not a JSON file because a reorder, a claim or a requeue touches several rows and must
land whole or not at all, and a crash in the middle of a write must leave the last good state.
Nothing here runs a pipeline or knows about HTTP. `QueueStore` is thread safe.

The file may hold anything, so a row is an item only when what decides its place and its work is
of the kind this version writes. What only reports on it, its last error and the length of its
video, reads as unknown instead.
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3
import threading
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from enum import StrEnum
from pathlib import Path
from types import NoneType
from typing import Any, cast, get_args, get_type_hints

from backend.core.damaged import ProblemLog, set_aside
from backend.core.data_lock import DataFolderUnusable
from backend.core.jobs import JobOptions
from backend.core.jsontext import parse_json
from backend.core.model import Step
from backend.core.notices import (
    BATCH_ALREADY_IN,
    BATCH_BAD_ORDER,
    QUEUE_CANNOT_SET_ASIDE,
    QUEUE_ROWS_UNREADABLE,
    QUEUE_SET_ASIDE,
    Notice,
    from_json,
    noticed,
    to_json,
)
from backend.core.source_langs import SOURCES
from backend.core.term_lists import TermChoice

log = logging.getLogger(__name__)

TIMING_WINDOW = 10
"""How many recent runs of a step the ETA averages over."""


class ItemState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def finished(self) -> bool:
        return self in (ItemState.DONE, ItemState.FAILED, ItemState.CANCELLED)


class OnDone(StrEnum):
    NOTIFY = "notify"
    SLEEP = "sleep"
    SHUTDOWN = "shutdown"


class QueueError(ValueError):
    """A request the queue cannot honour because of the state it is in or what it names."""


@dataclass(frozen=True, slots=True)
class QueueSettings:
    """What to do when the queue runs out of work. Sleep and shutdown need `allow_power`."""

    on_done: OnDone = OnDone.NOTIFY
    allow_power: bool = False

    def __post_init__(self) -> None:
        if self.on_done is not OnDone.NOTIFY and not self.allow_power:
            raise QueueError(f"on_done {self.on_done.value!r} needs allow_power to be true")


@dataclass(frozen=True, slots=True)
class QueueItem:
    id: str
    position: int
    video_path: str
    project_id: str
    options: JobOptions
    state: ItemState
    created_at_ms: int
    started_at_ms: int | None = None
    finished_at_ms: int | None = None
    attempts: int = 0
    last_error: str | None = None
    audio_s: float | None = None
    last_error_notices: tuple[Notice, ...] = ()
    """The notices inside `last_error`, so the window can word it."""
    playlist: str | None = None
    """The playlist the video joins once the item has made its subtitles. It is cleared once
    the video is in the list, so an item that still names one has not put its video there."""

    @property
    def target_lang(self) -> str:
        return self.options.target_lang

    @property
    def source_lang(self) -> str:
        return self.options.source_lang


@dataclass(frozen=True, slots=True)
class StepTiming:
    step: str
    audio_s: float
    seconds: float


_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    position INTEGER NOT NULL,
    video_path TEXT NOT NULL,
    project_id TEXT NOT NULL,
    options TEXT NOT NULL,
    state TEXT NOT NULL,
    created_at_ms INTEGER NOT NULL,
    started_at_ms INTEGER,
    finished_at_ms INTEGER,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    audio_s REAL,
    last_error_notices TEXT,
    playlist TEXT
);
CREATE TABLE IF NOT EXISTS timings (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    step TEXT NOT NULL,
    audio_s REAL NOT NULL,
    seconds REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
_COLUMNS = (
    "id, position, video_path, project_id, options, state, created_at_ms, started_at_ms, "
    "finished_at_ms, attempts, last_error, audio_s, last_error_notices, playlist"
)
_ADDED_COLUMNS = {"last_error_notices": "TEXT", "playlist": "TEXT"}
"""Columns that a `queue.db` of an earlier version lacks. Each is added when the file opens."""
_OWN_ENGINES = 1
"""The `user_version` of a queue file whose items hold the speech engine of their own source."""
_TOLD = "told_unreadable"
"""The `meta` key of the row numbers of the unreadable rows that the person was told of."""


def options_json(options: JobOptions) -> str:
    """A field added later is left out at its default, so that a release before it can still read
    the queue."""
    doc = asdict(options)
    if not options.keep_script:
        del doc["keep_script"]
    del doc["terms"]
    if options.terms is not None:
        doc["terms"] = options.terms.to_json()
    # a release before term lists reads this field, which only the per-job glossary filled
    doc["glossary"] = []
    return json.dumps(doc, ensure_ascii=False)


_OPTION_TYPES: dict[str, tuple[type, ...]] = {
    name: get_args(hint) or (hint,)
    for name, hint in get_type_hints(JobOptions).items()
    if name != "terms"
}


def _checked(name: str, value: object, kinds: tuple[type, ...]) -> Any:
    """`value`, when it is of one of `kinds` exactly and can be sent on. Raises `ValueError`."""
    if type(value) not in kinds:
        raise ValueError(f"{name} is a {type(value).__name__}")
    if isinstance(value, str):
        value.encode("utf-8")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{name} is not a finite number")
    return cast("Any", value)


def _known(value: object, kind: type) -> Any:
    """`value` when `_checked` takes it as a `kind`, else None."""
    try:
        return _checked("", value, (kind,))
    except ValueError:
        return None


def options_from_json(text: str) -> JobOptions:
    raw = cast("dict[str, Any]", parse_json(text))
    # only the HTTP API could fill the old per-job glossary, and term lists replace it
    raw.pop("glossary", None)
    terms = TermChoice.parse(raw.pop("terms")) if "terms" in raw else None
    for name in raw.keys() & _OPTION_TYPES.keys():
        _checked(name, raw[name], _OPTION_TYPES[name])
    return JobOptions(terms=terms, **raw)


def _stored_notices(text: str | None) -> tuple[Notice, ...]:
    try:
        return () if text is None else from_json(parse_json(text))
    except (TypeError, ValueError):
        return ()


_NO_QUEUE_REACHES = 2**31


def _item(row: Sequence[Any]) -> QueueItem:
    def text(name: str, value: object) -> str:
        return _checked(name, value, (str,))

    def whole(name: str, value: object) -> int:
        return _checked(name, value, (int,))

    return QueueItem(
        id=text("id", row[0]),
        position=whole("position", row[1]),
        video_path=text("video_path", row[2]),
        project_id=text("project_id", row[3]),
        options=options_from_json(text("options", row[4])),
        state=ItemState(text("state", row[5])),
        created_at_ms=whole("created_at_ms", row[6]),
        started_at_ms=_checked("started_at_ms", row[7], (int, NoneType)),
        finished_at_ms=_checked("finished_at_ms", row[8], (int, NoneType)),
        attempts=whole("attempts", row[9]),
        last_error=_known(row[10], str),
        audio_s=_known(row[11], float),
        last_error_notices=_stored_notices(row[12]),
        playlist=_known(row[13], str),
    )


def _text_or_bytes(raw: bytes) -> str | bytes:
    """Stored text that is not UTF-8 stays bytes, so the row that holds it is told apart. Left to
    itself, SQLite refuses the whole query."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw


def _timing(row: Sequence[Any]) -> StepTiming | None:
    step, audio_s, seconds = row
    numbers = (audio_s, seconds)
    if step not in tuple(Step) or not all(
        isinstance(n, float) and math.isfinite(n) for n in numbers
    ):
        return None
    return StepTiming(step, audio_s, seconds)


def open_queue(path: Path, problems: ProblemLog) -> QueueStore:
    """The queue in `path`. A damaged file is set aside and an empty queue takes its place. Rows
    that cannot be read stay in the file, and `problems` says so once."""
    store = _open_or_set_aside(path, problems)
    try:
        store.tell_unreadable(
            lambda count: problems.add(QUEUE_ROWS_UNREADABLE(file=str(path), count=str(count)))
        )
    except (OSError, sqlite3.Error):
        log.warning("the unreadable rows of %s were not recorded", path, exc_info=True)
    return store


def _open_or_set_aside(path: Path, problems: ProblemLog) -> QueueStore:
    try:
        return QueueStore(path)
    except sqlite3.OperationalError:
        raise  # busy or cannot be opened: nothing says that its content is damaged
    except sqlite3.DatabaseError as exc:
        try:
            moved = set_aside(path, ("-wal", "-shm"))
        except OSError as held:
            said = QUEUE_CANNOT_SET_ASIDE(file=str(path), error=str(held))
            raise noticed(DataFolderUnusable, said) from held
        problems.add(QUEUE_SET_ASIDE(file=str(path), moved=str(moved), error=str(exc)))
        return QueueStore(path)


class QueueStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.text_factory = _text_or_bytes
        try:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=FULL")
            self._check()
            self._db.executescript(_SCHEMA)
            self._add_columns()
            self._unreadable: set[str] = set()
            self._give_items_their_own_engine()
        except BaseException:
            self._db.close()
            raise

    def _check(self) -> None:
        """Raise `sqlite3.DatabaseError` on a file whose pages are damaged. Opening one succeeds
        as long as its first page is whole."""
        found = self._db.execute("PRAGMA quick_check(1)").fetchone()[0]
        if found != "ok":
            raise sqlite3.DatabaseError(found)

    def _add_columns(self) -> None:
        have = {row[1] for row in self._db.execute("PRAGMA table_info(items)")}
        for name, kind in _ADDED_COLUMNS.items():
            if name not in have:
                self._db.execute(f"ALTER TABLE items ADD COLUMN {name} {kind}")

    def _give_items_their_own_engine(self) -> None:
        """An earlier version queued a video with the default engine of the request's source when
        it named another source for the video, and running that item would recognise the video
        again with the wrong engine. This runs once per file, so that an engine a request names
        from now on stays."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= _OWN_ENGINES:
            return
        defaults = {source.engine for source in SOURCES.values()}
        changes: list[tuple[str, Sequence[Any]]] = []
        for item in self.items():
            options = item.options
            source = SOURCES.get(options.source_lang)
            if source and options.engine in defaults and options.engine != source.engine:
                right = options_json(replace(options, engine=source.engine))
                changes.append(("UPDATE items SET options = ? WHERE id = ?", (right, item.id)))
        self._tx([*changes, (f"PRAGMA user_version = {_OWN_ENGINES}", ())])

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _tx(self, statements: Iterable[tuple[str, Sequence[Any]]]) -> int:
        """Run the statements as one transaction. Returns the rows changed by the last one."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                changed = 0
                for sql, args in statements:
                    changed = self._db.execute(sql, args).rowcount
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")
            return changed

    def _rows(self, sql: str, args: Sequence[Any] = ()) -> list[Any]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def recover(self) -> list[str]:
        """Put the items a dead backend left running back in the queue, ahead of nothing else
        (they keep their position). Returns their ids. Their step cache lets a rerun resume."""
        ids = [r[0] for r in self._rows("SELECT id FROM items WHERE state = 'running'")]
        self._tx([("UPDATE items SET state = 'queued' WHERE state = 'running'", ())])
        return ids

    def _readable(self, rows: Iterable[Sequence[Any]]) -> list[QueueItem]:
        """The items of `rows`. A row that does not parse is no item: it is not listed or run, and
        it stays in the file as it is."""
        found: list[QueueItem] = []
        for row in rows:
            try:
                found.append(_item(row))
            except (AttributeError, KeyError, TypeError, ValueError):
                if row[0] not in self._unreadable:
                    self._unreadable.add(row[0])
                    log.warning(
                        "queue item %s cannot be read; left as it is", row[0], exc_info=True
                    )
        return found

    def tell_unreadable(self, say: Callable[[int], None]) -> None:
        """Call `say` with how many rows are no item and were not told of before, if any."""
        with self._lock:
            rows = self._rows(f"SELECT rowid, {_COLUMNS} FROM items")
            unreadable = [row[0] for row in rows if not self._readable([row[1:]])]
            try:
                told = set(cast("list[int]", parse_json(self._meta(_TOLD) or "[]")))
            except (TypeError, ValueError):
                told = set[int]()
            if new := [row for row in unreadable if row not in told]:
                say(len(new))
                self._set_meta(_TOLD, json.dumps(unreadable))

    def items(self) -> list[QueueItem]:
        return self._readable(self._rows(f"SELECT {_COLUMNS} FROM items ORDER BY position"))

    def get(self, item_id: str) -> QueueItem | None:
        rows = self._rows(f"SELECT {_COLUMNS} FROM items WHERE id = ?", (item_id,))
        return next(iter(self._readable(rows)), None)

    def _end(self) -> int:
        """The position behind every item. A row whose position is no number, or one that no queue
        reaches, has no say: counting on from it would give a position that cannot be read."""
        sql = (
            "SELECT COALESCE(MAX(position), -1) + 1 FROM items "
            "WHERE typeof(position) = 'integer' AND position < ?"
        )
        return self._rows(sql, (_NO_QUEUE_REACHES,))[0][0]

    def add(
        self,
        video_path: str,
        project_id: str,
        options: JobOptions,
        audio_s: float | None,
        now_ms: int,
        playlist: str | None = None,
    ) -> QueueItem:
        """Append an item. The same video into the same language twice while the first is not
        finished is a `QueueError`, whatever language it is spoken in: a project holds one.
        `created_at_ms` is later than every other item's, so it orders the items as they were
        added, which the playlists they join keep."""
        with self._lock:
            latest = self._rows(
                "SELECT MAX(created_at_ms) FROM items "
                "WHERE typeof(created_at_ms) = 'integer' AND created_at_ms < ?",
                (_NO_QUEUE_REACHES**2,),
            )[0][0]
            now_ms = now_ms if latest is None else max(now_ms, latest + 1)
            for item in self.items():
                if (
                    item.project_id == project_id
                    and item.target_lang == options.target_lang
                    and not item.state.finished
                ):
                    raise noticed(
                        QueueError, BATCH_ALREADY_IN(item=item.id, state=item.state.value)
                    )
            row = self._end()
            item = QueueItem(
                uuid.uuid4().hex,
                row,
                video_path,
                project_id,
                options,
                ItemState.QUEUED,
                now_ms,
                audio_s=audio_s,
                playlist=playlist,
            )
            self._tx(
                [
                    (
                        f"INSERT INTO items ({_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            item.id,
                            item.position,
                            video_path,
                            project_id,
                            options_json(options),
                            item.state.value,
                            now_ms,
                            None,
                            None,
                            0,
                            None,
                            audio_s,
                            None,
                            playlist,
                        ),
                    )
                ]
            )
            return item

    def claim_next(self, now_ms: int) -> QueueItem | None:
        """Move the first queued item to running and count the attempt. None when there is none,
        or when it is no longer queued by the time of the change."""
        with self._lock:
            rows = self._rows(
                f"SELECT {_COLUMNS} FROM items WHERE state = 'queued' ORDER BY position"
            )
            waiting = self._readable(rows)
            if not waiting:
                return None
            item_id = waiting[0].id
            claimed = self._tx(
                [
                    (
                        "UPDATE items SET state = 'running', started_at_ms = ?, "
                        "finished_at_ms = NULL, attempts = attempts + 1, last_error = NULL, "
                        "last_error_notices = NULL "
                        "WHERE id = ? AND state = 'queued'",
                        (now_ms, item_id),
                    )
                ]
            )
            return self.get(item_id) if claimed == 1 else None

    def move(self, item_id: str, frm: Sequence[ItemState], to: ItemState, now_ms: int) -> bool:
        """Change the state of an item that is in one of the states `frm`. False when it is not,
        so a caller that lost a race sees it. A finish time is set for a finished state."""
        marks = ",".join("?" * len(frm))
        finished = now_ms if to.finished else None
        return (
            self._tx(
                [
                    (
                        f"UPDATE items SET state = ?, finished_at_ms = ? "
                        f"WHERE id = ? AND state IN ({marks})",
                        (to.value, finished, item_id, *(s.value for s in frm)),
                    )
                ]
            )
            == 1
        )

    def finish(
        self,
        item_id: str,
        state: ItemState,
        now_ms: int,
        error: str | None,
        notices: Sequence[Notice] = (),
        *,
        joined: bool = False,
    ) -> None:
        """`joined` says that the video is in the item's playlist now, which then waits for
        nothing more from the item."""
        stored = json.dumps(to_json(notices), ensure_ascii=False) if notices else None
        self._tx(
            [
                (
                    "UPDATE items SET state = ?, finished_at_ms = ?, last_error = ?, "
                    "last_error_notices = ?, "
                    "playlist = CASE WHEN ? THEN NULL ELSE playlist END WHERE id = ?",
                    (state.value, now_ms, error, stored, joined, item_id),
                )
            ]
        )

    def settle_playlist(self, item_id: str) -> None:
        """A finished item's video is in its playlist, or no playlist wants it: stop waiting."""
        self._tx([("UPDATE items SET playlist = NULL WHERE id = ?", (item_id,))])

    def to_end(self, item_id: str) -> None:
        """Retry: queue a finished item again, behind every other item."""
        with self._lock:
            end = self._end()
            self._tx(
                [
                    (
                        "UPDATE items SET state = 'queued', position = ?, finished_at_ms = NULL "
                        "WHERE id = ? AND state IN ('failed', 'cancelled')",
                        (end, item_id),
                    )
                ]
            )

    def set_audio_s(self, item_id: str, audio_s: float) -> None:
        with self._lock:
            self._tx([("UPDATE items SET audio_s = ? WHERE id = ?", (audio_s, item_id))])

    def reorder(self, ids: Sequence[str]) -> None:
        """Put `ids` first, in that order. The other items follow in their current order."""
        with self._lock:
            known = [i.id for i in self.items()]
            if len(set(ids)) != len(ids) or not set(ids) <= set(known):
                raise noticed(QueueError, BATCH_BAD_ORDER())
            order = [*ids, *(i for i in known if i not in set(ids))]
            self._tx(
                [
                    ("UPDATE items SET position = ? WHERE id = ?", (pos, i))
                    for pos, i in enumerate(order)
                ]
            )

    def remove(self, ids: Iterable[str]) -> list[str]:
        """Delete finished items among `ids`. Returns the ids deleted."""
        with self._lock:
            gone = [i.id for i in self.items() if i.id in set(ids) and i.state.finished]
            self._tx([("DELETE FROM items WHERE id = ?", (i,)) for i in gone])
            return gone

    def drop_project(self, project_id: str) -> list[str]:
        """Delete every row of a project that is being deleted, rows that cannot be read included.
        Returns the ids of the items deleted."""
        with self._lock:
            gone = [i.id for i in self.items() if i.project_id == project_id]
            self._tx([("DELETE FROM items WHERE project_id = ?", (project_id,))])
            return gone

    def settings(self) -> QueueSettings:
        raw = self._meta("settings")
        if raw is None:
            return QueueSettings()
        try:
            data = cast("dict[str, Any]", parse_json(raw))
            return QueueSettings(OnDone(data["on_done"]), bool(data["allow_power"]))
        except (ValueError, KeyError, TypeError):
            log.warning("queue settings in the queue file are invalid; using the safe default")
            return QueueSettings()

    def set_settings(self, settings: QueueSettings) -> None:
        text = json.dumps({"on_done": settings.on_done.value, "allow_power": settings.allow_power})
        self._set_meta("settings", text)

    @property
    def paused(self) -> bool:
        return self._meta("paused") == "1"

    def set_paused(self, paused: bool) -> None:
        self._set_meta("paused", "1" if paused else "0")

    def _meta(self, key: str) -> str | None:
        rows = self._rows("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0][0] if rows else None

    def _set_meta(self, key: str, value: str) -> None:
        self._tx([("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))])

    def record_timings(self, timings: Iterable[StepTiming]) -> None:
        self._tx(
            [
                (
                    "INSERT INTO timings (step, audio_s, seconds) VALUES (?, ?, ?)",
                    (t.step, t.audio_s, t.seconds),
                )
                for t in timings
            ]
        )

    def recent_timings(self) -> list[StepTiming]:
        """The last `TIMING_WINDOW` runs of each step."""
        rows = self._rows(
            "SELECT step, audio_s, seconds FROM timings t WHERE seq IN ("
            "SELECT seq FROM timings WHERE step = t.step ORDER BY seq DESC LIMIT ?)",
            (TIMING_WINDOW,),
        )
        return [timing for row in rows if (timing := _timing(row))]
