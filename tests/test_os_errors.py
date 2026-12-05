"""A route that fails on the disk answers the window with a body it can read.

The window is another origin, so a reply without the CORS header is hidden from it, and it can only
say that the service cannot be reached."""

from __future__ import annotations

import errno
import os
import sqlite3
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from test_api import AUTH, TOKEN, Rig, open_client

from backend.api.auth import GuardConfig
from backend.core import subtitle_io
from backend.core.queue_store import QueueStore
from backend.main import AppConfig, create_app

APP = "http://tauri.localhost"
GUARD = GuardConfig(TOKEN, frozenset({"testserver"}))


@pytest.fixture
def client(tmp_path: Path) -> Generator[Any]:
    app = create_app(AppConfig(tmp_path / "data", GUARD, Rig().resolve))
    with open_client(app, {**AUTH, "Origin": APP}) as c:
        yield c


@pytest.fixture
def video(tmp_path: Path) -> Path:
    path = tmp_path / "talk.mp4"
    path.write_bytes(b"not a real video")
    return path


def _fail_writes(monkeypatch: pytest.MonkeyPatch, error: OSError) -> None:
    def fail(_fd: int) -> None:
        raise error

    monkeypatch.setattr(subtitle_io.os, "fsync", fail)


def _full() -> OSError:
    return OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))


def test_a_full_disk_is_said_to_the_window(
    client: Any, video: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fail_writes(monkeypatch, _full())

    reply = client.post("/api/projects", json={"video_path": str(video)})

    assert reply.status_code == 507
    assert reply.headers["access-control-allow-origin"] == APP
    [notice] = reply.json()["notices"]
    assert notice["code"] == "service.diskFull"
    assert reply.json()["detail"]["message"] == notice["message"]
    assert "No space left" in notice["message"]


def test_windows_own_disk_full_code_counts(
    client: Any, video: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = OSError(errno.EINVAL, "There is not enough space on the disk")
    error.winerror = 112  # pyright: ignore[reportAttributeAccessIssue]
    _fail_writes(monkeypatch, error)

    reply = client.post("/api/projects", json={"video_path": str(video)})

    assert reply.status_code == 507
    assert reply.json()["notices"][0]["code"] == "service.diskFull"


def test_a_full_database_is_a_full_disk(
    client: Any, video: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_args: object, **_kwargs: object) -> None:
        error = sqlite3.OperationalError("database or disk is full")
        error.sqlite_errorcode = sqlite3.SQLITE_FULL
        error.sqlite_errorname = "SQLITE_FULL"
        raise error

    monkeypatch.setattr(QueueStore, "add", fail)

    reply = client.post("/api/queue/items", json={"items": [{"path": str(video)}]})

    assert reply.status_code == 507
    assert reply.headers["access-control-allow-origin"] == APP
    assert reply.json()["notices"][0]["code"] == "service.diskFull"


def test_any_other_system_error_is_a_readable_500(
    client: Any, video: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _fail_writes(monkeypatch, OSError(errno.EIO, "I/O error"))

    reply = client.post("/api/projects", json={"video_path": str(video)})

    assert reply.status_code == 500
    assert reply.headers["access-control-allow-origin"] == APP
    assert reply.json()["notices"][0]["code"] == "service.operationFailed"
    assert "I/O error" in reply.json()["detail"]["message"]
    assert any(record.exc_info for record in caplog.records), "the traceback is kept in the log"


def test_a_locked_file_is_still_a_409(
    client: Any, video: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fail_writes(monkeypatch, PermissionError(errno.EACCES, "denied", str(video)))

    reply = client.post("/api/projects", json={"video_path": str(video)})

    assert reply.status_code == 409
    assert reply.json()["notices"][0]["code"] == "download.locked"
