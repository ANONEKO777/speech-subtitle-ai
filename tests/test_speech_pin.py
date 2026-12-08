"""An ordinary job never recognizes the speech of a translated project again, and a folder that
holds translations its record cannot account for is left as it is."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_api import open_client
from test_chinese import ChineseTalk, words
from test_japanese import TestPipeline as JapaneseRuns
from test_japanese import ja_settings
from test_pipeline import SETTINGS, Fakes
from test_queue import QueueRig, make_app
from test_source_lock import CHINESE_SETTINGS, code_of, hashes

from backend.core.model import Project, Step, StepStatus
from backend.core.pipeline import PipelineError, Settings, run
from backend.core.projects import ProjectStore
from backend.core.subtitle_io import parse_project, read_text_file, render_project, write_text_file

SPEECH = ("audio.wav", "chunks.json", "segments.json", "subs.en.json", "en.srt")


@pytest.fixture
def video(tmp_path: Path) -> Path:
    path = tmp_path / "talk.mp4"
    path.write_bytes(b"video")
    return path


def touched(video: Path) -> None:
    stat = video.stat()
    os.utime(video, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))


def project_of(folder: Path) -> Project:
    return parse_project(read_text_file(folder / "project.json"))


def speech_of(folder: Path) -> dict[str, bytes]:
    return {name: (folder / name).read_bytes() for name in SPEECH}


def what_ran_on_the_speech(fakes: Fakes) -> tuple[int, int, int]:
    return fakes.extracted, fakes.split, fakes.transcribed


Change = Callable[[Settings, Path], Settings]
CHANGES: dict[str, Change] = {
    "asr-model": lambda s, v: replace(s, asr_identity="whisper@2"),
    "asr-engine": lambda s, v: replace(s, asr_engine="another-engine"),
    "vad-model": lambda s, v: replace(s, vad_identity="silero@2"),
    "cue-rules": lambda s, v: replace(s, cues=replace(s.cue_rules, max_line_chars=30)),
    "video-time": lambda s, v: (touched(v), s)[1],
    "video-content": lambda s, v: (v.write_bytes(b"another video, and a longer one"), s)[1],
}


@pytest.mark.parametrize("change", CHANGES.values(), ids=CHANGES)
def test_adding_a_language_never_recognizes_a_translated_talk_again(
    tmp_path: Path, video: Path, change: Change
) -> None:
    folder = tmp_path / "p"
    run(video, folder, SETTINGS, Fakes().ports())
    speech, chinese = speech_of(folder), (folder / "subs.zh-TW.json").read_bytes()

    added = Fakes(mark="한")
    korean = replace(change(SETTINGS, video), target_lang="ko")
    report = run(video, folder, korean, added.ports())

    assert report.ran == (Step.TRANSLATE, Step.EXPORT, Step.SUMMARIZE)
    assert what_ran_on_the_speech(added) == (0, 0, 0)
    assert speech_of(folder) == speech
    assert (folder / "subs.zh-TW.json").read_bytes() == chinese
    done = project_of(folder)
    assert done.state(Step.TRANSLATE, "zh-TW").status is StepStatus.DONE
    assert done.state(Step.TRANSLATE, "ko").status is StepStatus.DONE


def test_the_same_language_again_after_a_model_update_does_nothing(
    tmp_path: Path, video: Path
) -> None:
    folder = tmp_path / "p"
    run(video, folder, SETTINGS, Fakes().ports())
    before = hashes(folder)

    report = run(video, folder, replace(SETTINGS, asr_identity="whisper@2"), Fakes().ports())

    assert report.ran == ()
    assert hashes(folder) == before


def test_a_translated_talk_takes_a_new_language_without_its_audio(
    tmp_path: Path, video: Path
) -> None:
    folder = tmp_path / "p"
    run(video, folder, SETTINGS, Fakes().ports())
    for name in ("audio.wav", "chunks.json", "segments.json"):
        (folder / name).unlink()
    added = Fakes(mark="한")

    run(video, folder, replace(SETTINGS, target_lang="ko"), added.ports())

    assert what_ran_on_the_speech(added) == (0, 0, 0)
    assert (folder / "subs.ko.json").is_file()


def test_a_translated_talk_whose_source_cues_are_gone_is_not_recognized_again(
    tmp_path: Path, video: Path
) -> None:
    folder = tmp_path / "p"
    run(video, folder, SETTINGS, Fakes().ports())
    (folder / "subs.en.json").unlink()
    before = hashes(folder)
    fakes = Fakes()

    with pytest.raises(PipelineError) as refused:
        run(video, folder, replace(SETTINGS, target_lang="ko"), fakes.ports())

    assert code_of(refused) == "run.sourceSubsMissing"
    assert str(folder / "subs.en.json") in str(refused.value)
    assert (*what_ran_on_the_speech(fakes), fakes.llm_opened) == (0, 0, 0, 0)
    assert hashes(folder) == before


def chinese_into_english(video: Path, folder: Path) -> None:
    settings = replace(CHINESE_SETTINGS, target_lang="en")
    run(video, folder, settings, ChineseTalk(words=words("我们开发软件。")).ports())


def japanese_into_chinese(video: Path, folder: Path) -> None:
    run(video, folder, ja_settings(), JapaneseRuns.ja_fakes().ports())


def english_into_chinese(video: Path, folder: Path) -> None:
    run(video, folder, SETTINGS, Fakes().ports())


def translated_but_never_exported(video: Path, folder: Path) -> None:
    english_into_chinese(video, folder)
    for exported in ("zh-TW.srt", "bilingual.ass", "bilingual.vtt"):
        (folder / exported).unlink()


TALKS = {
    "chinese-into-english": chinese_into_english,
    "japanese-into-chinese": japanese_into_chinese,
    "english-into-chinese": english_into_chinese,
    "never-exported": translated_but_never_exported,
}
DAMAGE: dict[str, Callable[[Path], object]] = {
    "empty": lambda record: record.write_bytes(b""),
    "zeros": lambda record: record.write_bytes(b"\x00" * 64),
    "missing": lambda record: record.unlink(),
}


def finished(tmp_path: Path, video: Path, talk: Callable[[Path, Path], None]) -> Path:
    info, _ = ProjectStore(tmp_path / "data" / "projects").create(video)
    talk(video, info.folder)
    return info.folder


def import_and_queue(tmp_path: Path, video: Path) -> tuple[Any, Any]:
    with open_client(make_app(tmp_path, QueueRig(), None)) as client:
        client.post("/api/queue/pause")
        imported = client.post("/api/projects", json={"video_path": str(video)})
        queued = client.post("/api/queue/items", json={"items": [{"path": str(video)}]}).json()
    return imported, queued


@pytest.mark.parametrize("damage", DAMAGE.values(), ids=DAMAGE)
@pytest.mark.parametrize("talk", TALKS.values(), ids=TALKS)
def test_a_lost_record_over_translations_refuses_the_import_and_changes_nothing(
    tmp_path: Path,
    video: Path,
    talk: Callable[[Path, Path], None],
    damage: Callable[[Path], object],
) -> None:
    with open_client(make_app(tmp_path, QueueRig(), None)) as client:
        client.post("/api/queue/pause")
        made = client.post("/api/projects", json={"video_path": str(video)})
        folder = Path(made.json()["folder"])
        talk(video, folder)
        damage(folder / "project.json")
        before = hashes(folder)

        imported = client.post("/api/projects", json={"video_path": str(video)})
        queued = client.post("/api/queue/items", json={"items": [{"path": str(video)}]}).json()

    assert imported.status_code == 409, imported.text
    assert [n["code"] for n in imported.json()["notices"]] == ["project.recordLost"]
    assert queued["added"] == []
    assert [n["code"] for n in queued["skipped"][0]["reason_notices"]] == ["project.recordLost"]
    assert hashes(folder) == before


def replaced_by_an_earlier_build(video: Path, folder: Path) -> None:
    """What the app did before: the damaged record moved aside and a fresh English one started."""
    (folder / "project.json").rename(folder / "project.json.damaged-20261201-000000")
    write_text_file(folder / "project.json", render_project(Project(str(video))))


@pytest.mark.parametrize("talk", TALKS.values(), ids=TALKS)
def test_a_record_an_earlier_build_started_over_translations_is_not_run(
    tmp_path: Path, video: Path, talk: Callable[[Path, Path], None]
) -> None:
    folder = tmp_path / "p"
    talk(video, folder)
    replaced_by_an_earlier_build(video, folder)
    before = hashes(folder)
    fakes = Fakes()

    with pytest.raises(PipelineError) as refused:
        run(video, folder, SETTINGS, fakes.ports())

    assert code_of(refused) == "project.recordLost"
    assert (*what_ran_on_the_speech(fakes), fakes.llm_opened) == (0, 0, 0, 0)
    assert hashes(folder) == before


def test_such_a_record_that_since_ran_some_speech_still_protects_the_other_translation(
    tmp_path: Path, video: Path
) -> None:
    folder = tmp_path / "p"
    chinese_into_english(video, folder)
    replaced_by_an_earlier_build(video, folder)
    record = project_of(folder)
    started = replace(record.steps[Step.AUDIO], status=StepStatus.DONE, key="k")
    write_text_file(folder / "project.json", render_project(record.with_step(Step.AUDIO, started)))
    before = hashes(folder)

    with pytest.raises(PipelineError) as refused:
        run(video, folder, SETTINGS, Fakes().ports())

    assert code_of(refused) == "project.recordLost"
    assert hashes(folder) == before


def test_an_import_of_a_record_an_earlier_build_started_is_refused(
    tmp_path: Path, video: Path
) -> None:
    folder = finished(tmp_path, video, chinese_into_english)
    replaced_by_an_earlier_build(video, folder)
    before = hashes(folder)

    imported, queued = import_and_queue(tmp_path, video)

    assert imported.status_code == 409, imported.text
    assert [n["code"] for n in imported.json()["notices"]] == ["project.recordLost"]
    assert queued["added"] == []
    assert hashes(folder) == before


def test_a_damaged_record_over_speech_that_was_never_translated_starts_a_new_one(
    tmp_path: Path, video: Path
) -> None:
    with open_client(make_app(tmp_path, QueueRig(), None)) as client:
        folder = Path(
            client.post("/api/projects", json={"video_path": str(video)}).json()["folder"]
        )
        with pytest.raises(PipelineError):
            run(video, folder, SETTINGS, Fakes(fail_translate_after=0).ports())
        (folder / "project.json").write_bytes(b"")

        again = client.post("/api/projects", json={"video_path": str(video)})

    assert again.status_code == 201, again.text
    run(video, folder, SETTINGS, Fakes().ports())
    assert project_of(folder).steps[Step.TRANSLATE].status is StepStatus.DONE


def test_a_record_that_was_replaced_once_and_has_its_own_translation_works_as_ever(
    tmp_path: Path, video: Path
) -> None:
    folder = tmp_path / "p"
    folder.mkdir()
    (folder / "project.json.damaged-20261201-000000").write_bytes(b"")
    write_text_file(folder / "project.json", render_project(Project(str(video))))
    run(video, folder, SETTINGS, Fakes().ports())

    run(video, folder, replace(SETTINGS, target_lang="ko"), Fakes(mark="한").ports())

    assert project_of(folder).state(Step.TRANSLATE, "ko").status is StepStatus.DONE
