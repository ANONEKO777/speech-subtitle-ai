"""What a person or another program does to the folders of a project must not stop later reruns,
and removing an old folder never reaches what a link in it leads to."""

from __future__ import annotations

import errno
import os
import shutil
import stat
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from rerun_support import Engines, Studio, codes, contents, studio
from test_queue import make_link

from backend.core import project_folders
from backend.core.subtitle_io import rename_with_retry


@pytest.fixture(autouse=True)
def writable_again(tmp_path: Path) -> Generator[None]:
    """So that pytest can remove `tmp_path` after a test that marked files read-only."""
    yield
    for folder, folders, files in os.walk(tmp_path):
        for name in (*folders, *files):
            path = Path(folder) / name
            if not os.lstat(path).st_mode & stat.S_IWRITE:
                path.chmod(stat.S_IREAD | stat.S_IWRITE)


def read_only(*paths: Path) -> None:
    for path in paths:
        path.chmod(stat.S_IREAD)


def outside_folder(tmp_path: Path) -> Path:
    """A folder of the person's own, beside the data folder."""
    outside = tmp_path / "mine"
    outside.mkdir()
    (outside / "keep.txt").write_bytes(b"mine")
    (outside / "audio.wav").write_bytes(b"my own recording")
    return outside


def rerun_times(made: Studio, count: int) -> None:
    """`count` reruns in a row, each of speech the last one did not hear."""
    for number in range(count):
        made.engines.asr_identity = f"whisper@{number + 10}"
        kind, data = made.rerun_to_end()
        assert kind == "done", (number, data)


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to remove such a file")
@pytest.mark.parametrize("marked", ["one-file", "every-file", "the-folder-too"])
def test_read_only_files_in_a_project_do_not_stop_later_reruns(tmp_path: Path, marked: str) -> None:
    with studio(tmp_path) as made:
        made.translate()
        files = [made.live / "zh-TW.srt"]
        if marked != "one-file":
            files = [p for p in made.live.iterdir() if p.is_file()]
        if marked == "the-folder-too":
            (made.live / "notes").mkdir()
            (made.live / "notes" / "n.txt").write_bytes(b"n")
            files += [made.live / "notes" / "n.txt", made.live / "notes", made.live]
        read_only(*files)

        rerun_times(made, 3)

    assert made.folders() == ["live", "previous"]


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to replace such a file")
def test_a_backup_with_read_only_watching_state_can_be_put_back(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.client.put(f"/api/projects/{made.pid}/playback", json={"position_s": 2.0})
        rerun_times(made, 1)
        old = contents(made.beside("previous"))
        read_only(made.beside("previous") / "playback.json")
        made_at = made.project()["previous"]["made_at_ms"]

        answer = made.client.post(
            f"/api/projects/{made.pid}/previous/restore", json={"made_at_ms": made_at}
        )

    assert answer.status_code == 200, answer.text
    assert contents(made.live)["subs.zh-TW.json"] == old["subs.zh-TW.json"]


@pytest.mark.parametrize("name", ["discard", "rerun", "ready"])
@pytest.mark.parametrize("there", [True, False], ids=["leads-somewhere", "leads-nowhere"])
def test_a_link_beside_a_project_is_never_followed_and_stops_nothing(
    tmp_path: Path, name: str, there: bool
) -> None:
    engines = Engines()
    with studio(tmp_path, engines) as made:
        made.translate()
        rerun_times(made, 1)
    outside = outside_folder(tmp_path)
    mine = contents(outside)
    make_link(made.beside(name), outside)
    if not there:
        shutil.rmtree(outside)

    with studio(tmp_path, engines) as again:
        live = contents(again.live)
        rerun_times(again, 2)

    assert again.folders() == ["live", "previous"]
    assert "subs.zh-TW.json" in live
    assert contents(outside) == mine if there else not outside.exists()


@pytest.mark.parametrize("name", ["rerun", "ready"])
@pytest.mark.parametrize("made_while", ["closed", "running"])
def test_a_link_to_a_whole_project_is_not_taken_for_new_results(
    tmp_path: Path, name: str, made_while: str
) -> None:
    """The link leads to what looks like the results of an earlier rerun."""
    engines = Engines()
    with studio(tmp_path, engines) as made:
        made.translate()
        old = contents(made.live)
    outside = tmp_path / "copy"
    shutil.copytree(made.live, outside)
    (outside / "segments.json").write_bytes(b"not what this project said")
    (outside / "rerun.json").write_bytes(b'{"source_lang": "en", "keep_script": false}')
    mine = contents(outside)
    if made_while == "closed":
        make_link(made.beside(name), outside)

    with studio(tmp_path, engines) as again:
        if made_while == "running":
            make_link(again.beside(name), outside)
        state = again.project()["rerun"]
        assert contents(again.live) == old
        rerun_times(again, 1)

    assert state is None
    assert contents(outside) == mine
    assert again.folders() == ["live", "previous"]
    assert not os.path.samefile(again.live, outside)


def test_a_project_folder_moved_by_hand_stays_whole_through_later_reruns(tmp_path: Path) -> None:
    engines = Engines()
    with studio(tmp_path, engines) as made:
        made.translate()
    moved = tmp_path / "moved"
    rename_with_retry(made.live, moved)
    (moved / "llama-server.log").write_bytes(b"log")
    make_link(made.live, moved)
    before = contents(moved)
    assert "audio.wav" in before

    with studio(tmp_path, engines) as again:
        rerun_times(again, 1)
        assert contents(moved) == before
        rerun_times(again, 2)

    assert again.folders() == ["live", "previous"]
    assert contents(moved) == before


def test_putting_back_a_project_that_was_moved_by_hand_uses_the_moved_folder(
    tmp_path: Path,
) -> None:
    engines = Engines()
    with studio(tmp_path, engines) as made:
        made.translate()
    moved = tmp_path / "moved"
    rename_with_retry(made.live, moved)
    make_link(made.live, moved)

    with studio(tmp_path, engines) as again:
        rerun_times(again, 1)
        made_at = again.project()["previous"]["made_at_ms"]
        answer = again.client.post(
            f"/api/projects/{again.pid}/previous/restore", json={"made_at_ms": made_at}
        )

    assert answer.status_code == 200, answer.text
    assert os.path.samefile(again.live, moved)


def test_a_backup_moved_by_hand_to_a_place_that_is_gone_does_not_stop_reruns(
    tmp_path: Path,
) -> None:
    """Such as a folder on a drive that is not connected."""
    engines = Engines()
    with studio(tmp_path, engines) as made:
        made.translate()
        rerun_times(made, 1)
    away = tmp_path / "away"
    rename_with_retry(made.beside("previous"), away)
    make_link(made.beside("previous"), away)
    rename_with_retry(away, tmp_path / "unplugged")
    kept = contents(tmp_path / "unplugged")

    with studio(tmp_path, engines) as again:
        rerun_times(again, 2)

    assert again.folders() == ["live", "previous"]
    assert contents(tmp_path / "unplugged") == kept


def test_the_free_space_of_a_moved_project_is_that_of_the_projects_drive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new results are written beside the link, not where it leads."""
    engines = Engines()
    with studio(tmp_path, engines) as made:
        made.translate()
    moved = tmp_path / "moved"
    rename_with_retry(made.live, moved)
    make_link(made.live, moved)
    real = shutil.disk_usage(tmp_path)

    def usage(path: Path) -> object:
        return real._replace(free=0) if os.path.samefile(path, moved) else real

    monkeypatch.setattr(shutil, "disk_usage", usage)
    with studio(tmp_path, engines) as again:
        rerun_times(again, 1)


def test_removing_an_old_backup_does_not_reach_through_a_link_inside_it(tmp_path: Path) -> None:
    outside = outside_folder(tmp_path)
    mine = contents(outside)
    with studio(tmp_path) as made:
        made.translate()
        make_link(made.live / "my videos", outside)

        rerun_times(made, 3)

    assert made.folders() == ["live", "previous"]
    assert contents(outside) == mine


def test_a_cancelled_rerun_removes_what_it_built_and_no_more(tmp_path: Path) -> None:
    outside = outside_folder(tmp_path)
    mine = contents(outside)
    with studio(tmp_path) as made:
        made.translate()
        made.engines.hears_new_words()
        made.engines.hold_asr = True
        made.engines.in_asr.clear()
        job = made.rerun()
        assert made.engines.in_asr.wait(10)
        make_link(made.beside("rerun") / "my videos", outside)

        made.cancel(job["id"])

    assert made.folders() == ["live"]
    assert contents(outside) == mine


def test_a_resumed_rerun_makes_only_the_languages_of_its_own_plan(tmp_path: Path) -> None:
    """An unfinished rerun of two languages, then the project goes back to having one."""
    with studio(tmp_path) as made:
        made.translate()
        rerun_times(made, 1)
        made.translate(target_lang="ko", summary_en=True)
        made.translate()
        made.engines.fail_translation_into = "zh-TW"
        made.engines.asr_identity = "whisper@20"
        assert made.rerun_to_end()[0] == "failed"
        assert "subs.ko.json" in contents(made.beside("rerun"))
        made.engines.fail_translation_into = None
        made_at = made.project()["previous"]["made_at_ms"]
        restored = made.client.post(
            f"/api/projects/{made.pid}/previous/restore", json={"made_at_ms": made_at}
        )
        assert restored.status_code == 200, restored.text
        assert list(made.project()["languages"]) == ["zh-TW"]
        transcribed = made.engines.transcribed

        assert made.rerun_to_end()[0] == "done"
        after = made.project()

    assert made.engines.transcribed == transcribed
    assert list(after["languages"]) == ["zh-TW"]
    files = set(contents(made.live))
    assert {"subs.zh-TW.json", "zh-TW.srt", "subs.en.json", "en.srt", "summary.md"} <= files
    left = {name for name in files if "ko" in name.split(".") or "en-ko" in name}
    assert left == set()
    assert "summary.en.md" not in files


def test_a_full_disk_while_the_swap_starts_is_said_as_such(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(path: Path, data: bytes) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with studio(tmp_path) as made:
        made.translate()
        made.client.put(f"/api/projects/{made.pid}/playback", json={"position_s": 2.0})
        old = contents(made.live)
        made.engines.hears_new_words()
        with monkeypatch.context() as patch:
            patch.setattr(project_folders, "write_bytes_file", full)
            kind, data = made.rerun_to_end()
        kept = contents(made.live)
        assert made.rerun_to_end()[0] == "done"

    assert (kind, data["error_notices"][0]["code"]) == ("failed", "rerun.swapNoSpace")
    assert kept == old


def test_a_full_disk_while_putting_back_is_said_as_such(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(path: Path, data: bytes) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with studio(tmp_path) as made:
        made.translate()
        made.client.put(f"/api/projects/{made.pid}/playback", json={"position_s": 2.0})
        rerun_times(made, 1)
        old = contents(made.live)
        made_at = made.project()["previous"]["made_at_ms"]
        monkeypatch.setattr(project_folders, "write_bytes_file", full)

        answer = made.client.post(
            f"/api/projects/{made.pid}/previous/restore", json={"made_at_ms": made_at}
        )

    assert (answer.status_code, codes(answer)) == (409, ["rerun.swapNoSpace"])
    assert contents(made.live) == old
    assert made.folders() == ["live", "previous"]


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to remove an open file")
def test_one_file_in_use_does_not_keep_the_rest_of_an_old_backup(tmp_path: Path) -> None:
    live = tmp_path / "p"
    folders = project_folders.Folders(live)
    for folder in (live, folders.previous, folders.discard, folders.discard / "b-folder"):
        folder.mkdir()
    for name in ("a-open.bin", "b-folder/c.txt", "d.wav"):
        (folders.discard / name).write_bytes(b"old")

    with (folders.discard / "a-open.bin").open("rb"):
        project_folders.settle(live)

        assert [p.name for p in folders.discard.iterdir()] == ["a-open.bin"]
    project_folders.settle(live)
    assert not folders.discard.exists()
