"""One video in one language is heard by one speech engine, however the job was asked for: a
second engine would recognise it again and write over the subtitles that its translations were
made from."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from test_api import GUARD, make_project, open_client, start_job, wait_status
from test_chinese import BIG_GPU, ChineseTalk, install_qwen, words
from test_resolve import install

import backend.main as app_main
from backend import cli
from backend.core.pipeline import Ports, Settings
from backend.engines.crispasr import ENGINE_ID as CRISPASR_ID
from backend.engines.whispercpp import ENGINE_ID as WHISPERCPP_ID
from backend.manager import resolve as manager

HEARD = {CRISPASR_ID: "我们开发软件。大家好。", WHISPERCPP_ID: "我们 开发 软体, 大家好,"}
SPEECH = ("segments.json", "subs.zh.json", "zh.srt")


class Machine:
    """A 24 GB machine with both speech engines installed, whose real resolver picks the engine.
    Each engine writes different words, as the real two do."""

    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.data = root / "data"
        install_qwen(install(self.data))
        self.video = root / "talks" / "talk.mp4"
        self.video.parent.mkdir()
        self.video.write_bytes(b"video")
        self.engines: list[str] = []
        real = manager.resolve

        def resolve(request: manager.Request, folder: Path) -> tuple[Settings, Ports]:
            settings, _ = real(request, folder, lambda: BIG_GPU)
            self.engines.append(settings.asr_engine)
            return settings, ChineseTalk(words=words(HEARD[settings.asr_engine])).ports()

        monkeypatch.setattr(manager, "resolve", resolve)
        monkeypatch.setattr(cli, "resolve", resolve)

        def on_the_gpu(user_data: Path) -> app_main.Compute:
            return app_main.Compute(False)

        monkeypatch.setattr(app_main, "compute_for", on_the_gpu)

    def app(self) -> Any:
        resolver = app_main.default_resolver(self.data)
        return app_main.create_app(app_main.AppConfig(self.data, GUARD, resolver))


def speech(folder: Path) -> dict[str, bytes]:
    return {name: (folder / name).read_bytes() for name in SPEECH}


def drained(client: Any) -> list[dict[str, Any]]:
    deadline = time.monotonic() + 20
    while True:
        items = client.get("/api/queue").json()["items"]
        if all(i["state"] in ("done", "failed", "cancelled") for i in items):
            assert all(i["state"] == "done" for i in items), items
            return items
        assert time.monotonic() < deadline, items
        time.sleep(0.02)


def queue(client: Any, body: dict[str, Any]) -> list[dict[str, Any]]:
    reply = client.post("/api/queue/items", json=body)
    assert reply.status_code == 201, reply.text
    assert reply.json()["skipped"] == [], reply.json()
    return reply.json()["added"]


def as_an_earlier_build_stored_them(queue_db: Path) -> None:
    """The engine of the request's language, English, on a video queued as Chinese."""
    with closing(sqlite3.connect(queue_db)) as db, db:
        for item_id, text in db.execute("SELECT id, options FROM items").fetchall():
            options = json.loads(text) | {"engine": "whispercpp"}
            db.execute("UPDATE items SET options = ? WHERE id = ?", (json.dumps(options), item_id))
        db.execute("PRAGMA user_version = 0")


def test_every_way_to_ask_for_a_job_hears_a_chinese_video_with_the_same_engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine = Machine(tmp_path, monkeypatch)
    video = str(machine.video)
    zh_en = {"path": video, "source_lang": "zh", "target_lang": "en"}
    zh_ja = zh_en | {"target_lang": "ja"}
    with open_client(machine.app()) as client:
        pid = make_project(client, machine.video)
        folder = Path(client.get(f"/api/projects/{pid}").json()["folder"])

        def job(**body: Any) -> None:
            wait_status(client, start_job(client, pid, **body)["id"], "done")

        def queued(body: dict[str, Any]) -> None:
            queue(client, body)
            drained(client)

        def held_then(command: str, item: dict[str, Any]) -> None:
            client.post("/api/queue/pause")
            [added] = queue(client, {"items": [item]})
            url = f"/api/queue/items/{added['id']}"
            if command == "retry":
                assert client.post(f"{url}/cancel").status_code == 200
            else:
                assert client.post(f"{url}/pause").status_code == 200
            assert client.post(f"{url}/{command}").status_code == 200
            client.post("/api/queue/resume")
            drained(client)

        job(source_lang="zh", target_lang="en")
        first = speech(folder)
        asked: dict[str, Callable[[], None]] = {
            "add a language": lambda: job(source_lang="zh", target_lang="ja"),
            "summary only": lambda: job(summary_only=True, target_lang="en"),
            "queued file": lambda: queued({"items": [zh_ja]}),
            "queued folder": lambda: queued(
                {"folders": [{"path": str(machine.video.parent), "source_lang": "zh"}]}
            ),
            "queued with shared options": lambda: queued(
                {"items": [{"path": video}], "options": {"source_lang": "zh"}}
            ),
            "queue retry": lambda: held_then("retry", zh_en),
            "queue resume": lambda: held_then("resume", zh_ja),
        }
        for way, ask in asked.items():
            before = len(machine.engines)
            ask()
            assert machine.engines[before:] == [CRISPASR_ID], way
            assert speech(folder) == first, way

        client.post("/api/queue/pause")
        client.delete("/api/queue/finished")
        queue(client, {"items": [zh_en]})
        [cancelled] = queue(client, {"items": [zh_ja]})
        assert client.post(f"/api/queue/items/{cancelled['id']}/cancel").status_code == 200
    as_an_earlier_build_stored_them(machine.data / "queue.db")
    before = len(machine.engines)
    with open_client(machine.app()) as client:
        assert client.post(f"/api/queue/items/{cancelled['id']}/retry").status_code == 200
        client.post("/api/queue/resume")
        drained(client)
    assert machine.engines[before:] == [CRISPASR_ID, CRISPASR_ID], "stored by an earlier build"
    assert speech(folder) == first, "stored by an earlier build"

    before = len(machine.engines)
    command = [video, "--project", str(folder), "--user-data", str(machine.data)]
    assert cli.main([*command, "--source-lang", "zh", "--lang", "en"]) == 0
    assert machine.engines[before:] == [CRISPASR_ID], "command line"
    assert speech(folder) == first, "command line"


def test_an_engine_that_a_request_names_is_used_and_is_still_named_after_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine = Machine(tmp_path, monkeypatch)
    with open_client(machine.app()) as client:
        client.post("/api/queue/pause")
        item = {"path": str(machine.video), "source_lang": "zh"}
        queue(client, {"items": [item], "options": {"engine": "whispercpp"}})
    with open_client(machine.app()) as client:
        client.post("/api/queue/resume")
        drained(client)
    assert machine.engines == [WHISPERCPP_ID]


@pytest.mark.parametrize("source", ["en", "ja"])
def test_a_queued_video_takes_the_engine_of_its_own_language_not_of_the_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    machine = Machine(tmp_path, monkeypatch)
    with open_client(machine.app()) as client:
        client.post("/api/queue/pause")
        body = {
            "items": [{"path": str(machine.video), "source_lang": source}],
            "options": {"source_lang": "zh"},
        }
        [added] = queue(client, body)
    assert added["options"]["engine"] == "whispercpp"
