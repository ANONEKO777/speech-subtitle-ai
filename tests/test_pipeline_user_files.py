"""A run must not remove or overwrite a file it did not make: not in a folder that was never a
project, and never the file it was given."""

from __future__ import annotations

import os
import threading
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from test_pipeline import SETTINGS, Fakes

from backend import cli
from backend.core import audio
from backend.core.notices import notices_of
from backend.core.pipeline import PipelineError, Ports, Settings, run


def contents(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


def code_of(error: BaseException) -> str:
    return notices_of(error)[0].code


def own_files(folder: Path, names: Sequence[str]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_text(f"the person's own {name}", encoding="utf-8")
    return folder


@pytest.mark.parametrize(
    "names",
    [
        ("audio.wav", "summary.md", "en.srt", "zh-TW.srt", "chunks.json", "notes.txt"),
        ("zh-TW.srt",),
        ("audio.wav.src.json",),
        ("failures.zh-TW.json",),
        ("llama-server.log",),
        (".audio.wav.partial",),
        ("subs.zh-TW.draft.json",),
        ("summary.en.md",),
    ],
    ids=[
        "many",
        "one-subtitle",
        "one-cache",
        "failures",
        "llm-log",
        "audio-partial",
        "translate-draft",
        "english-summary",
    ],
)
def test_a_folder_that_is_no_project_but_holds_a_file_a_run_writes_is_left_alone(
    tmp_path: Path, names: tuple[str, ...]
) -> None:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x")
    folder = own_files(tmp_path / "my videos", names)
    before = contents(folder)
    fakes = Fakes()

    with pytest.raises(PipelineError) as refused:
        run(video, folder, SETTINGS, fakes.ports())

    assert contents(folder) == before
    assert code_of(refused.value) == "run.folderNotAProject"
    assert str(folder) in str(refused.value) and names[0] in str(refused.value)


def test_a_folder_with_other_files_only_becomes_a_project_and_keeps_them(tmp_path: Path) -> None:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x")
    folder = own_files(tmp_path / "my videos", ("notes.txt", "holiday.srt"))

    run(video, folder, SETTINGS, Fakes().ports())

    assert (folder / "project.json").is_file() and (folder / "zh-TW.srt").is_file()
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "the person's own notes.txt"
    assert (folder / "holiday.srt").read_text(encoding="utf-8") == "the person's own holiday.srt"


@pytest.mark.parametrize("already_a_project", [False, True], ids=["plain-folder", "project"])
def test_an_input_that_is_a_file_the_run_writes_is_refused_and_survives(
    tmp_path: Path, already_a_project: bool
) -> None:
    folder = tmp_path / "recording"
    folder.mkdir()
    if already_a_project:
        first = tmp_path / "talk.mp4"
        first.write_bytes(b"x")
        run(first, folder, SETTINGS, Fakes().ports())
    video = folder / "audio.wav"
    video.write_bytes(b"the only recording")
    before = contents(folder)

    def extract(video: Path, wav: Path, cancel: threading.Event) -> None:
        audio.extract(video, wav, cancel=cancel)

    real_audio = replace(Fakes().ports(), extract_audio=extract)

    with pytest.raises(PipelineError) as refused:
        run(video, folder, SETTINGS, real_audio)

    assert contents(folder) == before
    assert code_of(refused.value) == "run.inputIsOutput"
    assert str(video) in str(refused.value)


def test_an_input_that_is_the_same_file_as_an_output_under_another_name_is_refused(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "project"
    first = tmp_path / "talk.mp4"
    first.write_bytes(b"x")
    run(first, folder, SETTINGS, Fakes().ports())
    video = tmp_path / "linked.wav"
    os.link(folder / "audio.wav", video)

    with pytest.raises(PipelineError) as refused:
        run(video, folder, SETTINGS, Fakes().ports())

    assert code_of(refused.value) == "run.inputIsOutput"


def test_the_command_line_says_why_and_fails_without_touching_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x")
    folder = own_files(tmp_path / "my videos", ("audio.wav",))
    before = contents(folder)

    def resolved(_request: object, _folder: Path) -> tuple[Settings, Ports]:
        return SETTINGS, Fakes().ports()

    monkeypatch.setattr(cli, "resolve", resolved)

    code = cli.main([str(video), "--project", str(folder)])

    assert code == cli.EXIT_FAILED
    assert contents(folder) == before
    assert "audio.wav" in capsys.readouterr().err
