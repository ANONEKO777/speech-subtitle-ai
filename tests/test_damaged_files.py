"""A damaged file in the data folder must not keep the app from starting: it is moved aside, never
deleted, the app starts with the defaults, and the window is told until the person has read it."""

from __future__ import annotations

import json
import sqlite3
import stat
import sys
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_api import GUARD, open_client
from test_queue import QueueRig, add, options_for, video

from backend import main as app_main
from backend.core import damaged
from backend.core.damaged import ProblemLog
from backend.core.queue_store import QueueStore, open_queue
from backend.core.source_langs import SOURCES
from backend.main import AppConfig, create_app
from backend.manager import storage
from backend.manager.secrets import LLM_KEY, DpapiSecretStore
from backend.manager.storage import Storage, StorageConfig


def start(data: Path) -> Any:
    rig = QueueRig()
    return open_client(create_app(AppConfig(data, GUARD, rig.resolve, probe=lambda _p: 60.0)))


def problems(client: Any) -> list[dict[str, Any]]:
    reply = client.get("/api/problems")
    assert reply.status_code == 200, reply.text
    return reply.json()["problems"]


def _queue_with_a_job(path: Path) -> bytes:
    store = QueueStore(path)
    for n in range(300):
        store.add(f"talk{n}.mp4", f"p{n}", options_for("zh-TW"), None, n)
    store.close()
    return path.read_bytes()


def _garbage(good: bytes) -> bytes:
    return b"garbage!" * 512


def _zeros(good: bytes) -> bytes:
    return bytes(len(good))


def _cut_header(good: bytes) -> bytes:
    return good[:60]


def _broken_page(good: bytes) -> bytes:
    """The header and the schema are whole, a page of rows is not: only a check finds it."""
    page = int.from_bytes(good[16:18], "big")
    start = page * 3
    assert len(good) > start + page
    return good[:start] + b"\xa5" * page + good[start + page :]


@pytest.mark.parametrize("damage", [_garbage, _zeros, _cut_header, _broken_page])
def test_a_damaged_queue_is_moved_aside_and_the_app_starts_with_an_empty_one(
    tmp_path: Path, damage: Any
) -> None:
    data = tmp_path / "data"
    queue = data / "queue.db"
    data.mkdir()
    damaged = damage(_queue_with_a_job(queue))
    queue.write_bytes(damaged)

    with start(data) as client:
        assert client.get("/api/queue").json()["items"] == []
        add(client, video(tmp_path, "after"))
        [told] = problems(client)

    [aside] = data.glob("queue.db.damaged-*")
    assert aside.read_bytes() == damaged
    assert told["message_notices"][0]["code"] == "queue.setAside"
    assert told["message_notices"][0]["params"]["moved"] == str(aside)
    assert str(aside) in told["message"]


_NO_GLOSSARY = '{"engine": "whispercpp"}'


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("options", _NO_GLOSSARY),
        ("options", "{ not json"),
        ("options", '"text"'),
        ("options", '{"glossary": [], "a_later_field": 1}'),
        ("state", "a_later_state"),
    ],
    ids=["no-glossary", "not-json", "not-an-object", "unknown-field", "unknown-state"],
)
@pytest.mark.parametrize("version", [0, 1])
def test_one_unreadable_row_stays_in_the_file_and_the_rest_of_the_queue_runs(
    tmp_path: Path, column: str, value: str, version: int
) -> None:
    data = tmp_path / "data"
    queue = data / "queue.db"
    store = QueueStore(queue)
    bad = store.add("bad.mp4", "p-bad", options_for("zh-TW"), None, 1)
    good = store.add("good.mp4", "p-good", options_for("zh-TW"), None, 2)
    store.close()
    with closing(sqlite3.connect(queue)) as db, db:
        db.execute(f"UPDATE items SET {column} = ? WHERE id = ?", (value, bad.id))
        db.execute(f"PRAGMA user_version = {version}")

    with start(data) as client:
        deadline = time.monotonic() + 10
        while True:
            reply = client.get("/api/queue")
            assert reply.status_code == 200, reply.text
            items = reply.json()["items"]
            # the video of the readable item is not there, so running it ends in "failed"
            if [i["state"] for i in items] == ["failed"]:
                break
            assert time.monotonic() < deadline, items
            time.sleep(0.02)
        assert [i["id"] for i in items] == [good.id]
        assert problems(client) == []

    with closing(sqlite3.connect(queue)) as db:
        kept = db.execute(f"SELECT {column} FROM items WHERE id = ?", (bad.id,)).fetchone()
    assert kept == (value,)
    assert not list(data.glob("*.damaged-*"))


def test_an_unreadable_row_does_not_stop_the_engine_correction_of_the_others(
    tmp_path: Path,
) -> None:
    queue = tmp_path / "queue.db"
    store = QueueStore(queue)
    bad = store.add("bad.mp4", "p-bad", options_for("zh-TW"), None, 1)
    chinese = replace(options_for("en"), source_lang="zh")
    wrong = store.add("zh.mp4", "p-zh", chinese, None, 2)
    store.close()
    with closing(sqlite3.connect(queue)) as db, db:
        db.execute("UPDATE items SET options = ? WHERE id = ?", (_NO_GLOSSARY, bad.id))
        db.execute("PRAGMA user_version = 0")

    store = QueueStore(queue)
    [item] = store.items()
    store.close()

    assert (item.id, item.options.engine) == (wrong.id, SOURCES["zh"].engine)


def test_log_files_still_there_after_the_refusal_go_aside_with_the_queue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write-ahead log left beside a new database would be replayed into it. SQLite usually
    removes the log itself when it closes a file it refuses, so the refusal is faked here."""
    queue = tmp_path / "queue.db"
    for suffix, content in (("", b"damaged"), ("-wal", b"old log"), ("-shm", b"old index")):
        queue.with_name(queue.name + suffix).write_bytes(content)
    opens = QueueStore.__init__

    def refuses_once(self: QueueStore, path: Path) -> None:
        monkeypatch.setattr(QueueStore, "__init__", opens)
        raise sqlite3.DatabaseError("database disk image is malformed")

    monkeypatch.setattr(QueueStore, "__init__", refuses_once)

    open_queue(queue, ProblemLog(tmp_path)).close()

    [aside] = [
        p for p in tmp_path.glob("queue.db.damaged-*") if p.name[-4:] not in ("-wal", "-shm")
    ]
    assert aside.read_bytes() == b"damaged"
    assert aside.with_name(aside.name + "-wal").read_bytes() == b"old log"
    assert aside.with_name(aside.name + "-shm").read_bytes() == b"old index"


def test_a_queue_that_another_program_holds_is_not_taken_for_damaged(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "queue.db").mkdir()  # cannot be opened, and nothing is wrong inside it

    with pytest.raises(sqlite3.OperationalError):
        start(data)

    assert not list(data.glob("*.damaged-*"))


@pytest.mark.parametrize(
    "content",
    [b"", bytes(64), b"{ not json", b"\xff\xfe\x00", b'{"models_dir": "relative"}', b"[]"],
    ids=["empty", "nul", "garbage", "not-text", "bad-value", "not-an-object"],
)
def test_an_unreadable_storage_file_is_moved_aside_and_the_forgotten_folder_is_said(
    tmp_path: Path, content: bytes
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "storage.json").write_bytes(content)

    with start(data) as client:
        saved = client.get("/api/settings").json()["storage"]
        told = problems(client)[0]

    [aside] = data.glob("storage.json.damaged-*")
    assert aside.read_bytes() == content
    assert not (data / "storage.json").exists()
    assert saved["custom_models_dir"] is None
    assert saved["models_dir"] == str(data / "models")
    assert told["message_notices"][0]["code"] == "storage.setAside"
    assert told["message_notices"][0]["params"]["moved"] == str(aside)
    assert "models folder" in told["message"]


def test_a_problem_stays_until_the_person_dismisses_it(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "storage.json").write_bytes(b"")
    (data / "queue.db").write_bytes(b"garbage!" * 512)
    with start(data) as client:
        assert len(problems(client)) == 2

    with start(data) as client:
        assert [p["message_notices"][0]["code"] for p in problems(client)] == [
            "queue.setAside",
            "storage.setAside",
        ]
        assert client.post("/api/problems/dismiss").status_code == 200
        assert problems(client) == []

    with start(data) as client:
        assert problems(client) == []


@pytest.mark.parametrize("content", [b"", b"{ not json", b'{"problems": [1, {"notices": 2}]}'])
def test_a_damaged_list_of_problems_does_not_keep_the_app_from_starting(
    tmp_path: Path, content: bytes
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "problems.json").write_bytes(content)

    with start(data) as client:
        assert problems(client) == []


def test_a_healthy_data_folder_reports_nothing_and_moves_nothing(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    moved = tmp_path / "my models"
    Storage(data).update(StorageConfig(moved))
    _queue_with_a_job(data / "queue.db")

    with start(data) as client:
        assert problems(client) == []
        assert client.get("/api/settings").json()["storage"]["models_dir"] == str(moved)
        assert len(client.get("/api/queue").json()["items"]) == 300

    assert not list(data.glob("*.damaged-*"))


def test_storage_is_written_even_when_an_old_temporary_name_is_taken(tmp_path: Path) -> None:
    (tmp_path / "storage.json.tmp").mkdir()

    Storage(tmp_path).update(StorageConfig(tmp_path / "models"))

    saved = json.loads((tmp_path / "storage.json").read_text(encoding="utf-8"))
    assert saved["models_dir"] == str(tmp_path / "models")


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows")
def test_the_key_is_written_even_when_an_old_temporary_name_is_taken(tmp_path: Path) -> None:
    (tmp_path / "secrets" / f"{LLM_KEY}.dpapi.tmp").mkdir(parents=True)
    store = DpapiSecretStore(tmp_path)

    store.set(LLM_KEY, "sk-INVENTED-for-this-test")

    assert store.get(LLM_KEY) == "sk-INVENTED-for-this-test"


def _saved_storage(data: Path) -> Any:
    return json.loads((data / "storage.json").read_text(encoding="utf-8"))


def _codes(told: list[dict[str, Any]]) -> list[str]:
    return [p["message_notices"][0]["code"] for p in told]


def test_a_storage_file_with_a_byte_order_mark_is_read_and_left_alone(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    moved = tmp_path / "my models"
    content = b"\xef\xbb\xbf" + json.dumps({"models_dir": str(moved)}).encode()
    (data / "storage.json").write_bytes(content)

    with start(data) as client:
        assert client.get("/api/settings").json()["storage"]["models_dir"] == str(moved)
        assert problems(client) == []

    assert (data / "storage.json").read_bytes() == content


@pytest.mark.parametrize(
    ("extra", "mirrors", "dropped"),
    [
        ({"theme": "dark"}, {}, ["theme"]),
        (
            {},
            {"https://good.invalid/": "https://m.invalid/", "https://bad.invalid/": "ftp://x/"},
            ["mirrors: https://bad.invalid/"],
        ),
        ({}, ["not", "a", "map"], ["mirrors"]),
    ],
    ids=["unknown-key", "one-bad-mirror", "mirrors-not-a-map"],
)
def test_what_is_valid_in_a_storage_file_is_kept_and_the_rest_is_said(
    tmp_path: Path, extra: dict[str, Any], mirrors: Any, dropped: list[str]
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    moved = tmp_path / "my models"
    content = json.dumps({"models_dir": str(moved), "mirrors": mirrors, **extra}).encode()
    (data / "storage.json").write_bytes(content)

    with start(data) as client:
        assert client.get("/api/settings").json()["storage"]["models_dir"] == str(moved)
        [told] = problems(client)
        assert client.post("/api/problems/dismiss").status_code == 200

    [aside] = data.glob("storage.json.damaged-*")
    assert aside.read_bytes() == content
    good = {k: v for k, v in dict(mirrors).items() if "good" in k} if dropped != ["mirrors"] else {}
    assert _saved_storage(data) == {"models_dir": str(moved), "mirrors": good}
    assert told["message_notices"][0]["code"] == "storage.partlyKept"
    assert told["message_notices"][0]["params"]["dropped"] == dropped
    assert told["message_notices"][0]["params"]["moved"] == str(aside)
    with start(data) as client:
        assert problems(client) == []


@pytest.mark.parametrize(
    ("content", "folder"),
    [
        (b'{"models_dir": "my models"}', "my models"),
        (b'{"models_dir": "E:\\\\big\\\\models",}', "E:\\big\\models"),
        (b'{"models_dir": "/volumes/models", "mirrors": {', "/volumes/models"),
    ],
    ids=["relative", "trailing-comma", "cut-off"],
)
def test_a_models_folder_that_cannot_be_kept_is_named(
    tmp_path: Path, content: bytes, folder: str
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "storage.json").write_bytes(content)

    with start(data) as client:
        told = problems(client)

    assert _codes(told) == ["storage.setAside", "storage.folderLost"]
    assert told[1]["message_notices"][0]["params"]["folder"] == folder
    assert folder in told[1]["message"]


def test_a_read_only_storage_file_keeps_its_models_folder(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    moved = tmp_path / "my models"
    (data / "storage.json").write_text(json.dumps({"models_dir": str(moved), "theme": 1}))
    (data / "storage.json").chmod(stat.S_IREAD)

    with start(data) as client:
        assert client.get("/api/settings").json()["storage"]["models_dir"] == str(moved)
        assert _codes(problems(client)) == ["storage.partlyKept"]


def test_a_crash_before_the_kept_settings_are_written_loses_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    moved = tmp_path / "my models"
    content = json.dumps({"models_dir": str(moved), "theme": 1}).encode()
    (data / "storage.json").write_bytes(content)

    def power_cut(_target: Path, _payload: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(storage, "write_json_atomic", power_cut)
        with pytest.raises(KeyboardInterrupt):
            storage.set_aside_unreadable_config(data, ProblemLog(data))
    assert (data / "storage.json").read_bytes() == content

    storage.set_aside_unreadable_config(data, ProblemLog(data))

    assert Storage(data).models_root == moved


DEEP = b"[" * 200_000


@pytest.mark.parametrize(
    "name", ["storage.json", "settings.json", "problems.json", "installed.json", "selftest.json"]
)
def test_json_nested_too_deeply_to_read_does_not_keep_the_app_from_starting(
    tmp_path: Path, name: str
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / name).write_bytes(DEEP)

    with start(data) as client:
        assert client.get("/api/settings").status_code == 200
        assert client.get("/api/inventory").status_code == 200
        assert client.get("/api/runtimes/selftest").status_code == 200


def test_the_main_file_is_moved_before_its_log_files_and_nothing_moves_when_it_cannot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue = tmp_path / "queue.db"
    names = ("queue.db", "queue.db-wal", "queue.db-shm")
    for name in names:
        (tmp_path / name).write_bytes(name.encode())
    renames = Path.rename

    def held(self: Path, target: Path) -> Path:
        if self == queue:
            raise PermissionError(13, "held", str(self))
        return renames(self, target)

    monkeypatch.setattr(Path, "rename", held)

    with pytest.raises(PermissionError):
        damaged.set_aside(queue, ("-wal", "-shm"))

    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(names)


def test_a_log_file_that_cannot_follow_puts_everything_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue = tmp_path / "queue.db"
    names = ("queue.db", "queue.db-wal", "queue.db-shm")
    for name in names:
        (tmp_path / name).write_bytes(name.encode())
    renames = Path.rename

    def held(self: Path, target: Path) -> Path:
        if self.name == "queue.db-shm":
            raise PermissionError(13, "held", str(self))
        return renames(self, target)

    monkeypatch.setattr(Path, "rename", held)

    with pytest.raises(PermissionError):
        damaged.set_aside(queue, ("-wal", "-shm"))

    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == {n: n.encode() for n in names}


def test_a_damaged_queue_that_cannot_be_moved_refuses_the_start_with_a_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "queue.db").write_bytes(b"garbage!" * 512)
    renames = Path.rename

    def held(self: Path, target: Path) -> Path:
        if self.name == "queue.db":
            raise PermissionError(13, "held", str(self))
        return renames(self, target)

    monkeypatch.setattr(Path, "rename", held)

    assert app_main.main(["--user-data", str(data)]) == 2

    said = capsys.readouterr()
    assert "READY" not in said.out
    assert '"code": "queue.cannotSetAside"' in said.err
    assert (data / "queue.db").read_bytes() == b"garbage!" * 512
