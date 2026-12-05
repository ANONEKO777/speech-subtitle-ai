"""A job may not change the speech of a project that has a finished translation: its source files
and translations share their names, so such a run would write over finished subtitles."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_chinese import ChineseTalk, words
from test_pipeline import SETTINGS, Fakes

from backend.core.model import Project, Step, StepStatus
from backend.core.notices import notices_of
from backend.core.pipeline import STEPS, PipelineError, Settings, derive_key, run
from backend.core.subtitle_io import parse_project, read_text_file, render_project

CHINESE_SETTINGS = Settings(SETTINGS.asr_engine, "a", "v", "l", source_lang="zh")


def translated_chinese(tmp: Path) -> tuple[Path, Path, Settings]:
    video, folder = tmp / "talk.mp4", tmp / "p"
    video.write_bytes(b"video")
    run(video, folder, CHINESE_SETTINGS, ChineseTalk(words=words("我们开发软件。")).ports())
    return video, folder, CHINESE_SETTINGS


def hashes(folder: Path) -> dict[str, str]:
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in folder.iterdir()
        if path.is_file()
    }


def code_of(refused: pytest.ExceptionInfo[PipelineError]) -> str:
    cause = refused.value.__cause__
    assert cause is not None
    return notices_of(cause)[0].code


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"source_lang": "en", "target_lang": "zh-TW", "cues": None}, "job.sourceLocked"),
        ({"source_lang": "ja", "target_lang": "en", "cues": None}, "job.sourceLocked"),
        ({"keep_script": True}, "job.scriptLocked"),
    ],
)
def test_a_job_in_other_speech_leaves_a_translated_project_as_it_was(
    tmp_path: Path, change: dict[str, Any], code: str
) -> None:
    video, folder, settings = translated_chinese(tmp_path)
    before = hashes(folder)
    fakes = Fakes()

    with pytest.raises(PipelineError) as refused:
        run(video, folder, replace(settings, **change), fakes.ports())

    assert code_of(refused) == code
    assert hashes(folder) == before
    assert (fakes.extracted, fakes.transcribed, fakes.llm_opened) == (0, 0, 0)


def test_the_same_speech_runs_and_finds_everything_done(tmp_path: Path) -> None:
    video, folder, settings = translated_chinese(tmp_path)

    assert run(video, folder, settings, Fakes().ports()).ran == ()


def test_a_translation_that_a_later_run_left_unfinished_still_locks_the_speech(
    tmp_path: Path,
) -> None:
    video, folder, settings = translated_chinese(tmp_path)
    broken = Fakes(words=words("我们开发软件。"), fail_translate_after=0)
    with pytest.raises(PipelineError):
        run(video, folder, replace(settings, llm_identity="another"), broken.ports())
    project = parse_project(read_text_file(folder / "project.json"))
    assert project.steps[Step.TRANSLATE].status is StepStatus.FAILED
    before = hashes(folder)

    with pytest.raises(PipelineError) as refused:
        run(video, folder, replace(settings, source_lang="ja", cues=None), Fakes().ports())

    assert code_of(refused) == "job.sourceLocked"
    assert hashes(folder) == before


def test_speech_with_no_finished_translation_can_be_taken_again_in_another_language(
    tmp_path: Path,
) -> None:
    video, folder = tmp_path / "talk.mp4", tmp_path / "p"
    video.write_bytes(b"video")
    with pytest.raises(PipelineError):
        run(video, folder, SETTINGS, Fakes(fail_translate_after=0).ports())

    run(video, folder, CHINESE_SETTINGS, ChineseTalk(words=words("我们开发软件。")).ports())

    assert parse_project(read_text_file(folder / "project.json")).source_lang == "zh"


def test_a_project_remembers_that_its_characters_were_kept(tmp_path: Path) -> None:
    video, folder = tmp_path / "talk.mp4", tmp_path / "p"
    video.write_bytes(b"video")
    kept = replace(CHINESE_SETTINGS, keep_script=True)
    run(video, folder, kept, ChineseTalk(words=words("我们开发软件。")).ports())

    assert parse_project(read_text_file(folder / "project.json")).keep_script is True
    with pytest.raises(PipelineError) as refused:
        run(video, folder, CHINESE_SETTINGS, Fakes().ports())
    assert code_of(refused) == "job.scriptLocked"


@pytest.mark.parametrize("source", ["en", "ja", "ja+en"])
def test_keeping_the_characters_means_nothing_for_speech_that_is_never_rewritten(
    source: str,
) -> None:
    plain = Settings("e", "a", "v", "l", source_lang=source)
    asked = Settings("e", "a", "v", "l", source_lang=source, keep_script=True)
    upstream = dict.fromkeys(Step, "k")

    assert asked == plain
    assert [derive_key(s, asked, "1:2", upstream) for s in STEPS] == [
        derive_key(s, plain, "1:2", upstream) for s in STEPS
    ]


@pytest.mark.parametrize("source", ["en", "ja", "ja+en", "zh"])
def test_a_project_file_names_the_character_setting_only_when_it_is_on(source: str) -> None:
    plain = Project("/talk.mp4", source_lang=source)

    assert "keep_script" not in render_project(plain)
    if source == "zh":
        kept = Project("/talk.mp4", source_lang=source, keep_script=True)
        assert '"keep_script": true' in render_project(kept)
        assert parse_project(render_project(kept)) == kept
