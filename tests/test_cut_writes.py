"""What is left behind when the app is closed or the power goes while a file is being written."""

from __future__ import annotations

import errno
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from manage_support import Rig
from test_manage import (
    VAD_MODEL,
    _wait_move,  # pyright: ignore[reportPrivateUsage]
)

from backend.core import render
from backend.core.languages import get
from backend.core.model import Cue
from backend.manager import storage_move

LOOK = render.SubtitleLook("both", True, 0.05, "#FFFFFF")


def start_burn(book: render.BurnBook, out: Path) -> render.BurnJob:
    cues = [Cue(0, 0, 900, "Hello", "你好")]
    wrap = get("zh-TW").wrap
    return book.start(
        out.parent / "talk.mp4",
        out,
        cues=cues,
        wrap=wrap,
        look=LOOK,
        offset_ms=0,
        start_s=0,
        duration_s=1,
    )


def test_a_burn_cut_off_by_closing_the_app_is_cleared_at_the_next_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    half_written, release = threading.Event(), threading.Event()

    def encode_forever(*args: object) -> None:
        partial = args[4]
        assert isinstance(partial, Path)
        partial.write_bytes(b"half a video")
        half_written.set()
        release.wait(30)

    monkeypatch.setattr(render.BurnBook, "_encode", encode_forever)
    exports, notes = tmp_path / "exports", tmp_path / "notes"
    exports.mkdir()
    (exports / "kept.mp4").write_bytes(b"a finished export")
    closed = render.BurnBook(notes)
    start_burn(closed, exports / "talk.burned.mp4")
    assert half_written.wait(30)
    assert len(list(exports.iterdir())) == 2

    render.BurnBook(notes)
    left = sorted(p.name for p in exports.iterdir())
    release.set()
    closed.shutdown()

    assert left == ["kept.mp4"]


def test_a_note_that_names_anything_but_a_half_written_burn_removes_nothing(tmp_path: Path) -> None:
    precious = tmp_path / "talk.mp4"
    precious.write_bytes(b"the video")
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "abc").write_text(str(precious), encoding="utf-8")
    (tmp_path / "notes" / "bad").write_bytes(b"\xff\xfe\x00")

    render.BurnBook(tmp_path / "notes")

    assert precious.read_bytes() == b"the video"


def test_a_model_copied_to_another_drive_is_on_the_disk_before_the_original_goes(
    rig: Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig.install("models", VAD_MODEL)
    done: list[str] = []

    def other_drive(*_args: object) -> None:
        raise OSError(errno.EXDEV, "not the same device")

    def noting(name: str, real: Callable[..., Any]) -> Callable[..., Any]:
        def call(*args: Any) -> Any:
            done.append(name)
            return real(*args)

        return call

    monkeypatch.setattr(storage_move.os, "link", other_drive)
    monkeypatch.setattr(storage_move.os, "fsync", noting("flushed", os.fsync))
    monkeypatch.setattr(storage_move.os, "replace", noting("named", os.replace))

    rig.client.post("/api/storage/move", json={"target": str(tmp_path / "target")})
    _wait_move(rig)

    assert rig.client.get("/api/storage/move").json()["state"] == "done"
    # The model is flushed, then given its name. The record of the new folder is written after.
    assert done[:2] == ["flushed", "named"] and done.count("flushed") == done.count("named")
    assert rig.asset(VAD_MODEL)["installed"]
