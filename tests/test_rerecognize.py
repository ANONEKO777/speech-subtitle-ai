"""Running speech recognition again: the old subtitles stay until the new ones are complete, and
are then kept as the backup."""

from __future__ import annotations

import errno
import json
import os
import shutil
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from rerun_support import Engines, Studio, codes, contents, studio, without
from test_api import events, wait_status
from test_pipeline import talk_words
from test_queue import wait_for
from test_speech_pin import replaced_by_an_earlier_build

from backend.api.jobs import JobBody
from backend.core import project_folders, recognition, rerecognize
from backend.core.jobs import Admit, Job
from backend.core.pipeline import RunReport
from backend.core.projects import ProjectStore

OLD_ONLY = ("audio.wav", "llama-server.log")
"""What the backup does without."""


def two_languages(made: Studio) -> None:
    """Korean first, Chinese last and so active, with an edit, an English summary and a place in
    the video."""
    made.translate(target_lang="ko")
    made.translate(summary_en=True)
    made.edit_first_cue("改過的字幕")
    made.client.put(
        f"/api/projects/{made.pid}/playback", json={"position_s": 7.5, "offset_ms": 250}
    )


def test_a_rerun_remakes_every_finished_language_and_keeps_the_old_set_as_the_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with studio(tmp_path) as made:
        two_languages(made)
        old = contents(made.live)
        made.engines.hears_new_words()
        made.engines.translated.clear()
        monkeypatch.setattr(recognition, "REVISION", recognition.REVISION + 1)

        assert made.rerun_to_end()[0] == "done"

        new = contents(made.live)
        after = made.project()
        playback = made.client.get(f"/api/projects/{made.pid}/playback").json()

    assert made.folders() == ["live", "previous"]
    assert contents(made.beside("previous")) == without(old, *OLD_ONLY)
    assert "edits.zh-TW.json" in old and "edits.zh-TW.json" not in new
    assert b"\xe6\x94\xb9\xe9\x81\x8e" not in new["subs.zh-TW.json"]
    for name in ("segments.json", "subs.en.json", "subs.zh-TW.json", "subs.ko.json"):
        assert new[name] != old[name], name
    assert {"summary.md", "summary.en.md", "summary.ko.md", "zh-TW.srt"} <= set(new)
    assert "rerun.json" not in new
    assert made.engines.transcribed == 2
    assert list(dict.fromkeys(made.engines.translated)) == ["ko", "zh-TW"]
    assert after["active_lang"] == "zh-TW"
    assert after["recognition"]["revision"] == recognition.REVISION
    assert after["recognition"]["older"] is False
    assert {lang: s["translate"]["status"] for lang, s in after["languages"].items()} == {
        "zh-TW": "done",
        "ko": "done",
    }
    assert after["previous"]["langs"] == ["zh-TW", "ko"]
    assert after["previous"]["source_lang"] == "en"
    assert after["previous"]["made_at_ms"] > 0
    assert after["rerun"] is None
    assert (playback["position_s"], playback["offset_ms"]) == (7.5, 250)


def test_the_old_subtitles_are_served_and_protected_while_the_rerun_runs(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        url = f"/api/projects/{made.pid}/subtitles?format=json"
        shown = made.client.get(url).json()
        old = contents(made.live)
        made.engines.hears_new_words()
        made.engines.hold_asr = True
        made.engines.in_asr.clear()
        job = made.rerun()
        assert made.engines.in_asr.wait(10)

        during = made.project()
        served = made.client.get(url).json()
        edit = made.client.put(url, json={"cues": shown["cues"]})
        add = made.client.post(f"/api/projects/{made.pid}/jobs", json={"target_lang": "ko"})
        again = made.client.post(f"/api/projects/{made.pid}/rerecognize", json={})
        files = contents(made.live)
        made.engines.hold_asr = False
        done = events(made.client, job["id"])
        reloaded = made.client.get(url).json()

    assert job["kind"] == "rerecognize"
    assert (during["active_job"], during["active_job_kind"]) == (job["id"], "rerecognize")
    assert during["rerun"] is None
    assert served == shown
    assert files == old
    assert (edit.status_code, codes(edit)) == (409, ["cues.jobUsing"])
    assert (add.status_code, again.status_code) == (409, 409)
    assert done[-1][0] == "done"
    assert reloaded != shown


def test_the_library_names_the_running_rerun_so_that_a_window_can_find_it(tmp_path: Path) -> None:
    def listed(made: Studio) -> list[str | None]:
        return [p["rerun_job"] for p in made.client.get("/api/projects").json()["projects"]]

    with studio(tmp_path) as made:
        made.translate()
        before = listed(made)
        made.engines.hears_new_words()
        made.engines.hold_asr = True
        made.engines.in_asr.clear()
        job = made.rerun()
        assert made.engines.in_asr.wait(10)

        during = listed(made)
        made.engines.hold_asr = False
        events(made.client, job["id"])
        after = listed(made)

    assert (before, during, after) == ([None], [job["id"]], [None])


def test_progress_names_the_language_and_never_goes_back(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate(target_lang="ko")
        made.translate()
        made.engines.hears_new_words()
        seen = events(made.client, made.rerun()["id"])

    progress = [data for kind, data in seen if kind == "progress"]
    shares = [data["overall"] for data in progress]
    assert shares == sorted(shares)
    assert shares[0] < 0.1 and 0.9 < shares[-1] <= 1
    assert {(d["lang"], d["part"], d["parts"]) for d in progress} == {("ko", 1, 2), ("zh-TW", 2, 2)}
    assert {d["step"] for d in progress if d["part"] == 2} == {"translate", "export", "summarize"}
    assert seen[-1][1]["overall"] == 1.0


def test_a_cancel_during_recognition_leaves_the_project_and_no_staging(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        two_languages(made)
        old = contents(made.live)
        made.engines.hold_asr = True
        made.engines.in_asr.clear()
        made.engines.hears_new_words()
        job = made.rerun()
        assert made.engines.in_asr.wait(10)

        made.cancel(job["id"])

        after = made.project()

    assert made.folders() == ["live"]
    assert contents(made.live) == old
    assert (after["rerun"], after["previous"]) == (None, None)


def test_a_service_that_closes_keeps_the_work_for_a_later_rerun(tmp_path: Path) -> None:
    engines = Engines()
    with studio(tmp_path, engines) as made:
        made.translate()
        old = contents(made.live)
        engines.hears_new_words()
        engines.hold_asr = True
        engines.in_asr.clear()
        made.rerun()
        assert engines.in_asr.wait(10)

    engines.hold_asr = False
    assert made.folders() == ["live", "rerun"]
    assert contents(made.live) == old
    with studio(tmp_path, engines) as again:
        stopped = again.project()["rerun"]

    assert stopped == {"state": "stopped", "step": "asr", "source_lang": "en", "keep_script": False}


@pytest.mark.parametrize(
    ("error", "step"),
    [("asr_error", "asr"), ("extract_error", "audio")],
    ids=["recognition-fails", "disk-full"],
)
def test_a_rerun_whose_speech_step_fails_leaves_the_project_as_it_was(
    tmp_path: Path, error: str, step: str
) -> None:
    with studio(tmp_path) as made:
        two_languages(made)
        old = contents(made.live)
        made.engines.hears_new_words()
        setattr(made.engines, error, OSError(errno.ENOSPC, "No space left on device"))

        kind, data = made.rerun_to_end()
        after = made.project()

    assert (kind, data["step"]) == ("failed", step)
    assert contents(made.live) == old
    assert made.folders() == ["live", "rerun"]
    assert after["rerun"]["step"] == step


def test_a_failed_second_language_keeps_the_work_and_the_next_rerun_recognizes_nothing(
    tmp_path: Path,
) -> None:
    with studio(tmp_path) as made:
        two_languages(made)
        old = contents(made.live)
        made.engines.hears_new_words()
        made.engines.fail_translation_into = "zh-TW"
        assert made.rerun_to_end()[0] == "failed"
        stopped = made.project()["rerun"]
        kept = contents(made.live)
        made.engines.fail_translation_into = None
        made.engines.translated.clear()
        before = made.engines.transcribed

        assert made.rerun_to_end()[0] == "done"

    assert stopped["step"] == "translate"
    assert kept == old
    assert made.engines.transcribed == before
    assert set(made.engines.translated) == {"zh-TW"}
    assert made.folders() == ["live", "previous"]


def a_new_speech_model(made: Studio) -> None:
    made.engines.asr_identity = "whisper@3"


def a_replaced_video(made: Studio) -> None:
    made.video.write_bytes(b"another video, and a longer one")


@pytest.mark.parametrize("change", [a_new_speech_model, a_replaced_video])
def test_staged_work_made_from_other_speech_is_not_resumed(
    tmp_path: Path, change: Callable[[Studio], None]
) -> None:
    with studio(tmp_path) as made:
        two_languages(made)
        made.engines.hears_new_words()
        made.engines.fail_translation_into = "zh-TW"
        made.rerun_to_end()
        made.engines.fail_translation_into = None
        before = made.engines.transcribed
        change(made)

        assert made.rerun_to_end()[0] == "done"

    assert made.engines.transcribed == before + 1


@pytest.mark.parametrize("had_one", [False, True], ids=["old-had-none", "old-had-one"])
def test_a_failed_summary_stops_the_rerun_only_when_there_was_one(
    tmp_path: Path, had_one: bool
) -> None:
    with studio(tmp_path) as made:
        made.engines.fail_summary_into = None if had_one else "zh-TW"
        made.client.post(f"/api/projects/{made.pid}/jobs", json={})
        first = made.project()["active_job"]
        if first:
            events(made.client, first)
        old = contents(made.live)
        made.engines.hears_new_words()
        made.engines.fail_summary_into = "zh-TW"

        kind, _ = made.rerun_to_end()
        after = made.project()

    if had_one:
        assert kind == "failed"
        assert contents(made.live) == old
        assert made.folders() == ["live", "rerun"]
    else:
        assert kind == "done"
        assert after["steps"]["translate"]["status"] == "done"
        assert after["steps"]["summarize"]["status"] != "done"
        assert contents(made.live)["segments.json"] != old["segments.json"]


def test_a_skipped_summary_never_reports_another_language_for_the_active_one(
    tmp_path: Path,
) -> None:
    with studio(tmp_path) as made:
        made.translate(target_lang="ko")
        made.engines.fail_summary_into = "zh-TW"
        first = made.client.post(f"/api/projects/{made.pid}/jobs", json={}).json()
        events(made.client, first["id"])
        made.engines.hears_new_words()

        kind, data = made.rerun_to_end()

    assert kind == "done"
    assert data["report"]["steps"] == []


def test_a_second_rerun_replaces_the_backup(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.engines.hears_new_words()
        made.rerun_to_end()
        second = contents(made.live)
        made.engines.asr_identity = "whisper@3"

        made.rerun_to_end()

    assert made.folders() == ["live", "previous"]
    assert contents(made.beside("previous")) == without(second, *OLD_ONLY)


def test_the_folders_beside_a_project_are_not_listed(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.rerun_to_end()
        for suffix in ("rerun", "ready", "discard"):
            shutil.copytree(made.beside("previous"), made.beside(suffix))

        listed = made.client.get("/api/projects").json()

    assert [p["id"] for p in listed["projects"]] == [made.pid]
    assert listed["unfinished"] == []


class Killed(BaseException):
    """Stands for the process ending. No `except Exception` or `except OSError` catches it."""


def kill_at_rename(patch: pytest.MonkeyPatch, number: int) -> list[str]:
    """Let `number` folder renames happen, then end the process at the next one. Returns the list
    that collects the suffix of each new name."""
    done: list[str] = []
    real = os.rename

    def rename(src: str | Path, dst: str | Path) -> None:
        if len(done) == number:
            raise Killed
        real(src, dst)
        done.append(Path(str(dst)).suffix)

    patch.setattr(os, "rename", rename)
    return done


def with_a_backup(made: Studio) -> None:
    made.translate()
    made.engines.hears_new_words()
    assert made.rerun_to_end()[0] == "done"
    made.engines.spoken, made.engines.asr_identity = talk_words(3), "whisper@3"


def run_the_job_in_this_thread(made: Studio, patch: pytest.MonkeyPatch, number: int) -> None:
    """A rerun killed after `number` renames, as `JobBook` would run it."""
    queued: list[tuple[Job, Callable[[Job], RunReport]]] = []

    def hold(job: Job, body: Callable[[Job], RunReport], admit: Admit | None = None) -> Job:
        queued.append((job, body))
        return job

    patch.setattr(made.client.app.state.jobs, "start", hold)
    made.client.post(f"/api/projects/{made.pid}/rerecognize", json={})
    kill_at_rename(patch, number)
    job, body = queued[0]
    job.start()
    with pytest.raises(Killed):
        body(job)


SWAP_RENAMES = (".ready", ".discard", ".previous", "")
"""The renames of a rerun over a project that has a backup, in order."""


def test_a_rerun_over_a_backup_renames_four_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with studio(tmp_path) as made:
        with_a_backup(made)
        done = kill_at_rename(monkeypatch, 99)

        assert made.rerun_to_end()[0] == "done"

    assert tuple(done) == SWAP_RENAMES


@pytest.mark.parametrize("renames", range(len(SWAP_RENAMES)))
def test_a_crash_between_any_two_renames_leaves_one_complete_project(
    tmp_path: Path, renames: int
) -> None:
    engines = Engines()
    with studio(tmp_path, engines) as made:
        with_a_backup(made)
        backup = contents(made.beside("previous"))
        old = contents(made.live)
        with pytest.MonkeyPatch.context() as patch:
            run_the_job_in_this_thread(made, patch, renames)

    committed = renames > 0
    root = made.root
    assert project_folders.recover(root) == []
    once = {p.name: contents(p) for p in root.iterdir()}
    assert project_folders.recover(root) == []

    assert {p.name: contents(p) for p in root.iterdir()} == once
    if committed:
        assert made.folders() == ["live", "previous"]
        assert contents(made.beside("previous")) == without(old, *OLD_ONLY)
        new = contents(made.live)
        assert new["segments.json"] != old["segments.json"]
        assert {"subs.en.json", "subs.zh-TW.json", "bilingual.ass", "summary.md"} <= set(new)
    else:
        assert made.folders() == ["live", "previous", "rerun"]
        assert contents(made.live) == old
        assert contents(made.beside("previous")) == backup


def test_a_service_that_starts_finishes_the_swap_a_crash_stopped(tmp_path: Path) -> None:
    engines = Engines()
    with studio(tmp_path, engines) as made:
        with_a_backup(made)
        old = contents(made.live)
        with pytest.MonkeyPatch.context() as patch:
            run_the_job_in_this_thread(made, patch, 3)
    assert not made.live.exists()

    with studio(tmp_path, engines) as again:
        after = again.project()

    assert again.folders() == ["live", "previous"]
    assert after["steps"]["translate"]["status"] == "done"
    assert contents(again.beside("previous")) == without(old, *OLD_ONLY)


@pytest.mark.parametrize("way", ["import", "job"])
def test_no_empty_project_is_started_where_a_swap_stopped(tmp_path: Path, way: str) -> None:
    with studio(tmp_path) as made:
        with_a_backup(made)
        old = contents(made.live)
        with pytest.MonkeyPatch.context() as patch:
            run_the_job_in_this_thread(made, patch, 3)
        assert not made.live.exists()

        if way == "import":
            answer = made.client.post("/api/projects", json={"video_path": str(made.video)})
            assert answer.status_code == 200, answer.text
        else:
            app = made.client.app
            settings, ports = made.engines.resolve(JobBody().options(), made.live)
            jobs = app.state.jobs
            job = jobs.submit(made.pid, made.video, made.live, settings, ports)
            wait_status(made.client, job.id, "done")

    assert made.folders() == ["live", "previous"]
    assert contents(made.beside("previous")) == without(old, *OLD_ONLY)
    assert "subs.zh-TW.json" in contents(made.live)


def test_an_import_during_a_swap_finds_the_project_and_makes_no_empty_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with studio(tmp_path) as made:
        made.translate()
        store = ProjectStore(made.root)
        found: list[bool] = []
        real = os.rename
        importing = threading.Thread(target=lambda: found.append(store.create(made.video)[1]))

        def rename(src: str, dst: str) -> None:
            real(src, dst)
            if str(dst).endswith(".previous"):
                importing.start()
                importing.join(0.3)
                assert importing.is_alive(), "the import did not wait for the swap"

        monkeypatch.setattr(os, "rename", rename)
        assert made.rerun_to_end()[0] == "done"
        importing.join(10)

    assert found == [False]


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows holds a folder of an open file")
@pytest.mark.parametrize("held", ["live", "previous"])
def test_a_file_open_in_another_program_stops_the_swap_and_the_next_rerun_only_swaps(
    tmp_path: Path, held: str
) -> None:
    with studio(tmp_path) as made:
        with_a_backup(made)
        old, backup = contents(made.live), contents(made.beside("previous"))
        folder = made.live if held == "live" else made.beside("previous")
        with (folder / "subs.en.json").open("rb"):
            kind, data = made.rerun_to_end()
            stopped = made.project()["rerun"]

        assert (kind, data["error_notices"][0]["code"]) == ("failed", "rerun.filesInUse")
        assert contents(made.live) == old
        assert contents(made.beside("previous")) == backup
        assert made.folders() == ["live", "previous", "ready"]
        assert stopped["state"] == "ready"
        transcribed, translated = made.engines.transcribed, len(made.engines.translated)

        assert made.rerun_to_end()[0] == "done"

    assert (made.engines.transcribed, len(made.engines.translated)) == (transcribed, translated)
    assert made.folders() == ["live", "previous"]
    assert contents(made.beside("previous")) == without(old, *OLD_ONLY)


def stop_the_swap(made: Studio, patch: pytest.MonkeyPatch) -> None:
    """A rerun whose results are whole and cannot be put in place."""
    real = os.rename

    def rename(src: str, dst: str) -> None:
        if str(dst).endswith(".previous"):
            raise PermissionError(13, "held by another program")
        real(src, dst)

    with patch.context() as held:
        held.setattr(os, "rename", rename)
        assert made.rerun_to_end()[0] == "failed"
    assert made.folders() == ["live", "ready"]


def test_an_edit_made_after_a_stopped_swap_is_not_replaced_when_the_service_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engines = Engines()
    with studio(tmp_path, engines) as made:
        made.translate()
        engines.hears_new_words()
        stop_the_swap(made, monkeypatch)

        made.edit_first_cue("之後改的")
        edited = contents(made.live)

    with studio(tmp_path, engines) as again:
        stopped = again.project()["rerun"]
        assert contents(again.live) == edited
        assert stopped["state"] == "stopped"

        assert again.rerun_to_end()[0] == "done"

    assert contents(again.beside("previous")) == without(edited, *OLD_ONLY)


def test_a_swap_that_stopped_is_finished_by_the_next_start_when_nothing_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engines = Engines()
    with studio(tmp_path, engines) as made:
        made.translate()
        old = contents(made.live)
        engines.hears_new_words()
        stop_the_swap(made, monkeypatch)

    with studio(tmp_path, engines) as again:
        pass

    assert again.folders() == ["live", "previous"]
    assert contents(again.beside("previous")) == without(old, *OLD_ONLY)


def test_a_start_that_cannot_finish_a_swap_says_so_and_leaves_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engines = Engines()
    with studio(tmp_path, engines) as made:
        made.translate()
        old = contents(made.live)
        engines.hears_new_words()
        stop_the_swap(made, monkeypatch)

    def held(src: str, dst: str) -> None:
        raise PermissionError(13, "held by another program")

    with monkeypatch.context() as patch:
        patch.setattr(os, "rename", held)
        with studio(tmp_path, engines) as again:
            problems = again.client.get("/api/problems").json()
            after = again.project()

    assert "rerun.filesInUse" in json.dumps(problems)
    assert contents(again.live) == old
    assert after["rerun"]["state"] == "ready"


@pytest.mark.parametrize(
    ("at", "ends"), [(".ready", "done"), ("last-language", "cancelled")], ids=["late", "in-time"]
)
def test_a_cancel_counts_until_the_new_results_are_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: str, ends: str
) -> None:
    with studio(tmp_path) as made:
        made.translate()
        old = contents(made.live)
        made.engines.hears_new_words()
        jobs = made.client.app.state.jobs
        started: list[Job] = []
        real_start, real_rename, real_run = jobs.start, os.rename, rerecognize.run

        def start(job: Job, body: Callable[[Job], RunReport], admit: Admit | None = None) -> Job:
            started.append(job)
            return real_start(job, body, admit)

        def rename(src: str, dst: str) -> None:
            if str(dst).endswith(at):
                started[0].request_cancel()
            real_rename(src, dst)

        def run(*args: Any, **kwargs: Any) -> RunReport:
            report = real_run(*args, **kwargs)
            if at == "last-language":
                started[0].request_cancel()
            return report

        monkeypatch.setattr(jobs, "start", start)
        monkeypatch.setattr(os, "rename", rename)
        monkeypatch.setattr(rerecognize, "run", run)

        kind, _ = made.rerun_to_end()

    assert kind == ends
    if ends == "done":
        assert contents(made.beside("previous")) == without(old, *OLD_ONLY)
        assert made.folders() == ["live", "previous"]
    else:
        assert contents(made.live) == old
        assert made.folders() == ["live"]


def test_a_disk_that_fills_while_the_swap_starts_moves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(path: Path, data: bytes) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with studio(tmp_path) as made:
        two_languages(made)
        old = contents(made.live)
        made.engines.hears_new_words()
        monkeypatch.setattr(project_folders, "write_bytes_file", full)

        assert made.rerun_to_end()[0] == "failed"

    assert contents(made.live) == old
    assert made.folders() == ["live", "ready"]


def test_a_start_on_a_full_disk_still_serves_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engines = Engines()
    with studio(tmp_path, engines) as made:
        made.translate()
        old = contents(made.live)
        engines.hears_new_words()
        stop_the_swap(made, monkeypatch)
        made.client.put(f"/api/projects/{made.pid}/playback", json={"position_s": 3.0})
        old = contents(made.live)

    def full(path: Path, data: bytes) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(project_folders, "write_bytes_file", full)
        with studio(tmp_path, engines) as again:
            after = again.project()

    assert contents(again.live) == old
    assert after["rerun"]["state"] == "ready"


def test_a_save_that_cannot_set_a_stopped_swap_aside_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.engines.hears_new_words()
        stop_the_swap(made, monkeypatch)
        url = f"/api/projects/{made.pid}/subtitles"
        cues = made.client.get(f"{url}?format=json").json()["cues"]
        cues[0]["zh"] = "之後改的"
        old = contents(made.live)

        def held(src: str, dst: str) -> None:
            raise PermissionError(13, "held by another program")

        monkeypatch.setattr(os, "rename", held)
        saved = made.client.put(url, json={"cues": cues})

    assert (saved.status_code, codes(saved)) == (409, ["rerun.filesInUse"])
    assert contents(made.live) == old


def test_two_requests_at_once_start_one_rerun(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.engines.hold_asr = True
        made.engines.hears_new_words()
        answers: list[int] = []
        url = f"/api/projects/{made.pid}/rerecognize"
        threads = [
            threading.Thread(
                target=lambda: answers.append(made.client.post(url, json={}).status_code)
            )
            for _ in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(20)
        job = made.project()["active_job"]
        made.engines.hold_asr = False
        wait_status(made.client, job, "done")

    assert sorted(answers) == [202, 409]


def refused_rerun(made: Studio, status: int, code: str | None, **body: object) -> None:
    before = contents(made.live) if made.live.is_dir() else {}
    answer = made.client.post(f"/api/projects/{made.pid}/rerecognize", json=body)

    assert answer.status_code == status, answer.text
    if code:
        assert codes(answer) == [code]
    assert made.folders() == ["live"]
    assert contents(made.live) == before


def test_a_project_with_no_finished_translation_is_refused(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        refused_rerun(made, 409, "cues.noTranslation")


def test_a_video_that_is_gone_is_refused(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.video.unlink()
        refused_rerun(made, 422, "video.gone")


def test_a_missing_model_is_refused_before_anything_is_written(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.engines.missing = "the model is not there"
        refused_rerun(made, 422, None)


def test_too_little_free_space_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with studio(tmp_path) as made:
        made.translate()
        usage = shutil.disk_usage(tmp_path)._replace(free=50_000_000)

        def nearly_full(path: Path) -> object:
            return usage

        monkeypatch.setattr(shutil, "disk_usage", nearly_full)
        refused_rerun(made, 507, "rerun.noSpace")


def test_an_unknown_project_and_an_unknown_field_are_refused(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        unknown = made.client.post("/api/projects/0000000000000000/rerecognize", json={})
        extra = made.client.post(f"/api/projects/{made.pid}/rerecognize", json={"engine": "x"})
        language = made.client.get(f"/api/projects/{made.pid}/rerecognize?source_lang=xx")

    assert (unknown.status_code, extra.status_code, language.status_code) == (404, 422, 422)


def test_a_chinese_project_keeps_its_characters_setting(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate(source_lang="zh", keep_script=True)
        made.engines.asr_identity = "whisper@2"
        made.engines.asked.clear()

        assert made.rerun_to_end()[0] == "done"
        after = made.project()

    assert [(o.source_lang, o.keep_script, o.target_lang) for o in made.engines.asked] == [
        ("zh", True, "en")
    ]
    assert (after["source_lang"], after["keep_script"]) == ("zh", True)
    assert "我们".encode() in contents(made.live)["subs.zh.json"]


def test_a_rerun_in_another_video_language_says_first_what_it_cannot_make(
    tmp_path: Path,
) -> None:
    with studio(tmp_path) as made:
        made.translate(target_lang="ja")
        made.translate()
        old = contents(made.live)
        url = f"/api/projects/{made.pid}/rerecognize"

        asked = made.client.get(f"{url}?source_lang=zh").json()
        unchanged = contents(made.live)
        assert made.rerun_to_end(source_lang="zh")[0] == "done"
        after = made.project()

    assert asked == {
        "source_lang": "zh",
        "keep_script": False,
        "targets": ["ja"],
        "dropped": ["zh-TW"],
        "added": [],
    }
    assert unchanged == old
    assert (after["source_lang"], after["active_lang"]) == ("zh", "ja")
    assert after["languages"]["ja"]["translate"]["status"] == "done"
    assert after["languages"].get("zh-TW", {}).get("translate", {}).get("status") != "done"
    assert "subs.zh-TW.json" not in contents(made.live)
    assert contents(made.beside("previous")) == without(old, *OLD_ONLY)
    assert after["previous"]["source_lang"] == "en"


def test_when_no_language_is_possible_the_new_sources_default_is_made(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        url = f"/api/projects/{made.pid}/rerecognize"

        asked = made.client.get(f"{url}?source_lang=zh").json()
        assert made.rerun_to_end(source_lang="zh")[0] == "done"
        after = made.project()

    assert (asked["targets"], asked["dropped"], asked["added"]) == (["en"], ["zh-TW"], ["en"])
    assert (after["source_lang"], after["active_lang"]) == ("zh", "en")


def test_other_paths_still_may_not_change_the_language(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.rerun_to_end(source_lang="zh")

        ordinary = made.client.post(f"/api/projects/{made.pid}/jobs", json={})

    assert (ordinary.status_code, codes(ordinary)) == (409, ["job.sourceLocked"])


def test_missing_source_cues_are_made_again_by_a_rerun(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        (made.live / "subs.en.json").unlink()
        added = made.client.post(f"/api/projects/{made.pid}/jobs", json={"target_lang": "ko"})
        _, failed = events(made.client, added.json()["id"])[-1]

        assert made.rerun_to_end()[0] == "done"
        made.translate(target_lang="ko")

    assert failed["error_notices"][0]["code"] == "run.sourceSubsMissing"
    assert (made.live / "subs.en.json").is_file()


def test_a_replaced_video_is_recognized_by_a_rerun_and_only_by_it(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        spoken = contents(made.live)["subs.en.json"]
        made.video.write_bytes(b"a different video at the same path, and a longer one")
        made.engines.hears_new_words()

        made.translate(target_lang="ko")
        added = contents(made.live)["subs.en.json"]
        transcribed = made.engines.transcribed
        assert made.rerun_to_end()[0] == "done"

    assert (added, transcribed) == (spoken, 1)
    assert made.engines.transcribed == 2
    assert contents(made.live)["subs.en.json"] != spoken


def test_a_record_that_cannot_account_for_a_translation_is_not_rerun(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate(target_lang="ko")
        replaced_by_an_earlier_build(made.video, made.live)
        record = json.loads((made.live / "project.json").read_text("utf-8"))
        (made.live / "project.json").write_text(json.dumps(record), "utf-8")
        refused_rerun(made, 409, "project.recordLost")


def test_a_readable_record_with_a_finished_translation_opens_from_the_library(
    tmp_path: Path,
) -> None:
    """A record that replaced a damaged one and has not redone every language the folder holds."""
    with studio(tmp_path) as made:
        made.translate(target_lang="ko")
        korean = contents(made.live)["subs.ko.json"]
        shutil.rmtree(made.live)
        made.client.post("/api/projects", json={"video_path": str(made.video)})
        (made.live / "project.json.damaged-20261201-000000").write_bytes(b"")
        made.translate()
        (made.live / "subs.ko.json").write_bytes(korean)
        before = contents(made.live)

        opened = made.client.post("/api/projects", json={"video_path": str(made.video)})
        run = made.client.post(f"/api/projects/{made.pid}/jobs", json={"target_lang": "ja"})
        _, failed = events(made.client, run.json()["id"])[-1]

    assert opened.status_code == 200, opened.text
    assert failed["error_notices"][0]["code"] == "project.recordLost"
    assert contents(made.live) == before


def test_a_batch_item_waits_for_the_rerun_and_runs_on_the_new_project(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.engines.hears_new_words()
        made.engines.hold_asr = True
        made.engines.in_asr.clear()
        job = made.rerun()
        assert made.engines.in_asr.wait(10)
        added = made.client.post(
            "/api/queue/items", json={"items": [{"path": str(made.video), "target_lang": "ko"}]}
        )
        assert added.json()["skipped"] == []
        made.engines.hold_asr = False
        wait_status(made.client, job["id"], "done")
        wait_for(made.client, {"talk": "done"})
        after = made.project()

    assert made.engines.transcribed == 2
    assert {
        lang for lang, s in after["languages"].items() if s["translate"]["status"] == "done"
    } == {
        "zh-TW",
        "ko",
    }
    assert "subs.ko.json" not in contents(made.beside("previous"))
