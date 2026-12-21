"""Recognising one part again when a file of the project cannot be written while the new ones go
in: the subtitles of every language stay from one set, never some old and some new."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from rerun_support import Studio, contents, studio
from test_pipeline import talk_words
from test_redo_range import a_project_with_a_hole, plan, redo_to_end, subs

from backend.core import redo_files

LANGS = ("subs.en.json", "subs.zh-TW.json", "subs.ko.json")

Fails = Callable[[Path, int], bool]
"""Whether the write of a file, the how-many-th write of the swap, is refused."""


def refuse_writes(monkeypatch: pytest.MonkeyPatch, fails: Fails) -> None:
    real = redo_files.write_bytes_file
    count = 0

    def flaky(path: Path, data: bytes) -> None:
        nonlocal count
        count += 1
        if fails(path, count):
            raise PermissionError(13, "the file is open in another program", str(path))
        real(path, data)

    monkeypatch.setattr(redo_files, "write_bytes_file", flaky)


def lengths(made: Studio) -> dict[str, int]:
    return {name: len(subs(made.live, name)) for name in LANGS}


def redo_folders(made: Studio) -> list[str]:
    return sorted(p.name for p in made.live.iterdir() if p.is_dir())


def test_a_write_refused_once_is_tried_again_and_the_change_is_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        before = lengths(made)
        made.engines.spoken = talk_words(5)
        refuse_writes(monkeypatch, lambda _, count: count == 3)

        kind, done = redo_to_end(made, 6000, 9000)

        monkeypatch.undo()
        after = lengths(made)
        left = redo_folders(made)
        can_undo = plan(made, 0, 1000).json()["can_undo"]

    assert kind == "done", done
    assert set(after.values()) == {before["subs.en.json"] + done["cues_after"]}
    assert left == [redo_files.PREVIOUS]
    assert can_undo is True


def test_a_file_that_stays_locked_puts_every_file_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        old = contents(made.live)
        made.engines.spoken = talk_words(5)
        refuse_writes(monkeypatch, lambda path, _: path.name == "subs.ko.json")

        kind, data = redo_to_end(made, 6000, 9000)

        monkeypatch.undo()
        files = contents(made.live)
        left = redo_folders(made)
        can_undo = plan(made, 0, 1000).json()["can_undo"]

    assert kind == "failed"
    assert "subs.ko.json" in data["error"]
    assert files == old
    assert left == []
    assert can_undo is False


@pytest.mark.parametrize("read", ["subtitles", "plan"])
def test_a_reader_finishes_a_change_that_could_not_be_written_or_put_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, read: str
) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        before = lengths(made)
        made.engines.spoken = talk_words(5)
        refuse_writes(monkeypatch, lambda _, count: count >= 3)

        kind, _ = redo_to_end(made, 6000, 9000)

        monkeypatch.undo()
        url = f"/api/projects/{made.pid}/subtitles?target_lang=ko&format=json"
        answer = made.client.get(url) if read == "subtitles" else plan(made, 0, 1000)
        after = lengths(made)
        left = redo_folders(made)

    assert kind == "failed"
    assert answer.status_code == 200
    assert len(set(after.values())) == 1 and after["subs.en.json"] > before["subs.en.json"]
    assert left == [redo_files.PREVIOUS]
