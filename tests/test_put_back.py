"""Putting back the subtitles that running speech recognition again replaced."""

from __future__ import annotations

import errno
import os
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from rerun_support import Studio, codes, contents, studio, without

from backend.core import project_folders

OLD_ONLY = ("audio.wav", "llama-server.log")


def rerun_once(made: Studio, **body: Any) -> tuple[dict[str, bytes], dict[str, bytes]]:
    """A translated and edited project, run again. The files before and after."""
    made.translate(summary_en=True)
    made.edit_first_cue("改過的字幕")
    old = contents(made.live)
    made.engines.hears_new_words()
    assert made.rerun_to_end(**body)[0] == "done"
    return old, contents(made.live)


def put_back(made: Studio, made_at_ms: int | None = None) -> Any:
    if made_at_ms is None:
        made_at_ms = made.project()["previous"]["made_at_ms"]
    return made.client.post(
        f"/api/projects/{made.pid}/previous/restore", json={"made_at_ms": made_at_ms}
    )


def failing_rename(nth: int) -> Callable[[Path, Path], None]:
    rename = project_folders.rename_with_retry
    calls: list[Path] = []

    def attempt(source: Path, target: Path) -> None:
        calls.append(source)
        if len(calls) == nth:
            raise PermissionError(errno.EACCES, "held by another program")
        rename(source, target)

    return attempt


def test_put_back_restores_the_old_files_and_edits_and_keeps_the_new_ones(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        old, new = rerun_once(made)
        made.client.put(
            f"/api/projects/{made.pid}/playback", json={"position_s": 7.5, "offset_ms": 250}
        )
        place = (made.live / "playback.json").read_bytes()

        response = put_back(made)
        playback = made.client.get(f"/api/projects/{made.pid}/playback").json()

    assert response.status_code == 200, response.text
    assert made.folders() == ["live", "previous"]
    assert without(contents(made.live), "playback.json") == without(old, *OLD_ONLY, "playback.json")
    assert (made.live / "playback.json").read_bytes() == place
    assert (playback["position_s"], playback["offset_ms"]) == (7.5, 250)
    assert without(contents(made.beside("previous")), "playback.json") == without(
        new, *OLD_ONLY, "playback.json"
    )
    assert response.json()["previous"]["made_at_ms"] > 0


def test_putting_back_twice_returns_to_the_result_of_the_rerun(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        old, new = rerun_once(made)

        assert put_back(made).status_code == 200
        assert put_back(made).status_code == 200

    assert contents(made.live) == without(new, *OLD_ONLY)
    assert contents(made.beside("previous")) == without(old, *OLD_ONLY)


def test_the_same_request_sent_twice_puts_back_once(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        old, _ = rerun_once(made)
        stamp = made.project()["previous"]["made_at_ms"]

        first = put_back(made, stamp)
        second = put_back(made, stamp)

    assert first.status_code == 200, first.text
    assert (second.status_code, codes(second)) == (409, ["rerun.backupChanged"])
    assert contents(made.live) == without(old, *OLD_ONLY)


def test_a_language_change_is_put_back_with_its_languages(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate(target_lang="ko")
        old, _ = rerun_once(made, source_lang="zh")
        changed = made.project()

        assert put_back(made).status_code == 200
        after = made.project()
        cues = made.client.get(
            f"/api/projects/{made.pid}/subtitles?format=json&target_lang=zh-TW"
        ).json()["cues"]

    assert changed["source_lang"] == "zh"
    assert after["source_lang"] == "en"
    assert set(after["languages"]) == {"zh-TW", "ko"}
    assert cues[0]["zh"] == "改過的字幕"
    assert after["previous"]["source_lang"] == "zh"
    assert (made.live / "segments.json").read_bytes() == old["segments.json"]


def test_a_restored_project_gains_a_language_without_recognizing_again(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        old, _ = rerun_once(made)
        assert put_back(made).status_code == 200
        heard = made.engines.transcribed

        made.translate(target_lang="ko")

    assert not (made.live / "audio.wav").exists()
    assert made.engines.transcribed == heard
    assert (made.live / "segments.json").read_bytes() == old["segments.json"]


def test_put_back_works_while_the_video_is_gone(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        old, _ = rerun_once(made)
        made.video.unlink()

        response = put_back(made)

    assert response.status_code == 200, response.text
    assert contents(made.live) == without(old, *OLD_ONLY)


def test_there_is_nothing_to_put_back_before_a_rerun(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        old = contents(made.live)

        response = put_back(made, 1)

    assert (response.status_code, codes(response)) == (404, ["rerun.noBackup"])
    assert contents(made.live) == old


def test_a_backup_whose_record_cannot_be_read_is_left_where_it_is(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        _, new = rerun_once(made)
        (made.beside("previous") / "project.json").write_text("{", encoding="utf-8")

        response = put_back(made, 1)

    assert (response.status_code, codes(response)) == (404, ["rerun.noBackup"])
    assert made.folders() == ["live", "previous"]
    assert contents(made.live) == new


def test_the_request_must_say_which_backup_it_saw(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        _, new = rerun_once(made)

        response = made.client.post(f"/api/projects/{made.pid}/previous/restore")

    assert response.status_code == 422
    assert contents(made.live) == new


def test_put_back_waits_for_the_job_on_the_project(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        _, new = rerun_once(made)
        stamp = made.project()["previous"]["made_at_ms"]
        made.engines.hold_asr = True
        made.engines.in_asr.clear()
        made.engines.asr_identity = "whisper@3"
        job = made.rerun()
        assert made.engines.in_asr.wait(10)

        response = put_back(made, stamp)
        files = contents(made.live)
        made.cancel(job["id"])

    assert (response.status_code, codes(response)) == (409, ["cues.jobUsing"])
    assert files == new
    assert made.folders() == ["live", "previous"]


def test_put_back_leaves_a_stopped_rerun_to_be_resumed(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        old, _ = rerun_once(made)
        made.engines.asr_identity = "whisper@3"
        made.engines.asr_error = OSError(errno.EIO, "gone")
        assert made.rerun_to_end()[0] == "failed"
        staged = contents(made.beside("rerun"))

        assert put_back(made).status_code == 200

    assert made.folders() == ["live", "previous", "rerun"]
    assert contents(made.beside("rerun")) == staged
    assert contents(made.live) == without(old, *OLD_ONLY)


def renames_of_put_back(made: Studio, done: int) -> None:
    """The folders as a service killed after `done` of put back's three renames leaves them."""
    live, previous, restore = made.live, made.beside("previous"), made.beside("restore")
    steps = [(previous, restore), (live, previous), (restore, live)]
    for source, target in steps[:done]:
        os.rename(source, target)


@pytest.mark.parametrize("done", [1, 2, 3])
def test_a_put_back_killed_between_two_renames_is_finished_at_the_next_start(
    tmp_path: Path, done: int
) -> None:
    with studio(tmp_path) as made:
        old, new = rerun_once(made)
    renames_of_put_back(made, done)

    for _ in range(2):
        with studio(tmp_path, made.engines) as again:
            assert again.project()["previous"] is not None

        assert made.folders() == ["live", "previous"]
        assert contents(made.live) == without(old, *OLD_ONLY)
        assert contents(made.beside("previous")) == without(new, *OLD_ONLY)


@pytest.mark.parametrize("nth", [1, 2, 3])
def test_a_put_back_that_cannot_move_a_folder_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, nth: int
) -> None:
    with studio(tmp_path) as made:
        old, new = rerun_once(made)
        stamp = made.project()["previous"]["made_at_ms"]
        monkeypatch.setattr(project_folders, "rename_with_retry", failing_rename(nth))

        response = put_back(made, stamp)

        monkeypatch.undo()
        assert (response.status_code, codes(response)) == (409, ["rerun.filesInUse"])
        assert made.folders() == ["live", "previous"]
        assert contents(made.live) == new
        assert without(contents(made.beside("previous")), "playback.json") == without(
            old, *OLD_ONLY, "playback.json"
        )
        assert put_back(made, stamp).status_code == 200


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to move an open file")
@pytest.mark.parametrize("held", ["live", "previous"])
def test_a_file_open_in_another_program_stops_put_back(tmp_path: Path, held: str) -> None:
    with studio(tmp_path) as made:
        _, new = rerun_once(made)
        folder = made.live if held == "live" else made.beside("previous")
        stamp = made.project()["previous"]["made_at_ms"]

        with (folder / "segments.json").open("rb"):
            response = put_back(made, stamp)

        assert (response.status_code, codes(response)) == (409, ["rerun.filesInUse"])
        assert made.folders() == ["live", "previous"]
        assert contents(made.live) == new
        assert put_back(made, stamp).status_code == 200


def test_an_edit_after_a_stopped_put_back_is_not_swapped_away_at_the_next_start(
    tmp_path: Path,
) -> None:
    with studio(tmp_path) as made:
        old, _ = rerun_once(made)
        renames_of_put_back(made, 1)
        made.edit_first_cue("停下後再改")
    with studio(tmp_path, made.engines) as again:
        cues = again.client.get(f"/api/projects/{again.pid}/subtitles?format=json").json()["cues"]

    assert cues[0]["zh"] == "停下後再改"
    assert made.folders() == ["live", "previous"]
    assert contents(made.beside("previous")) == without(old, *OLD_ONLY)


def test_a_rerun_whose_swap_stopped_does_not_come_in_over_what_was_put_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with studio(tmp_path) as made:
        old, _ = rerun_once(made)
        made.engines.asr_identity = "whisper@3"
        monkeypatch.setattr(project_folders, "rename_with_retry", failing_rename(3))
        assert made.rerun_to_end()[0] == "failed"
        monkeypatch.undo()
        assert made.folders() == ["live", "previous", "ready"]

        assert put_back(made).status_code == 200
    with studio(tmp_path, made.engines):
        pass

    assert contents(made.live) == without(old, *OLD_ONLY)
    assert made.folders() == ["live", "previous", "rerun"]


def test_a_rerun_after_a_stopped_put_back_keeps_the_live_subtitles_as_the_backup(
    tmp_path: Path,
) -> None:
    with studio(tmp_path) as made:
        _, new = rerun_once(made)
        renames_of_put_back(made, 1)
        made.engines.asr_identity = "whisper@3"

        assert made.rerun_to_end()[0] == "done"

    assert made.folders() == ["live", "previous"]
    assert contents(made.beside("previous")) == without(new, *OLD_ONLY)


def test_a_copy_of_the_backup_in_transit_is_not_listed_as_a_project(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        rerun_once(made)
        shutil.copytree(made.beside("previous"), made.beside("restore"))

        listed = made.client.get("/api/projects").json()["projects"]

    assert [p["id"] for p in listed] == [made.pid]
