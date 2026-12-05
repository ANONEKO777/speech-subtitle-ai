"""A damaged file in the data folder must not keep the app from starting: it is moved aside, never
deleted, the app starts with the defaults, and the window is told until the person has read it."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest
from test_api import GUARD, open_client
from test_queue import QueueRig, add, options_for, video

from backend.core.damaged import ProblemLog
from backend.core.queue_store import QueueStore, open_queue
from backend.main import AppConfig, create_app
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
        storage = client.get("/api/settings").json()["storage"]
        [told] = problems(client)

    [aside] = data.glob("storage.json.damaged-*")
    assert aside.read_bytes() == content
    assert not (data / "storage.json").exists()
    assert storage["custom_models_dir"] is None
    assert storage["models_dir"] == str(data / "models")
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
