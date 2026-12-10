"""Deleting a video from the library: the app's own data goes, and nothing of the person's."""

from __future__ import annotations

import errno
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from rerun_support import Engines, Studio, codes, studio
from test_api import GUARD, Client, open_client

from backend.core import damaged, notices, project_folders, render
from backend.core.deletion import Library
from backend.core.jobs import Job, JobBook
from backend.core.queue_store import QueueStore
from backend.core.render import BurnBook, BurnJob
from backend.main import AppConfig, create_app

VIDEO_BYTES = b"not a real video"


def tree(folder: Path) -> dict[str, bytes]:
    """Every file under `folder`, by its path in it."""
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def listed(client: Client) -> dict[str, list[str]]:
    body = client.get("/api/projects").json()
    return {key: [item["id"] for item in items] for key, items in body.items()}


NOTHING: dict[str, list[str]] = {"projects": [], "unfinished": []}


def ask(client: Client, pid: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{pid}/deletion")
    assert response.status_code == 200, response.text
    return response.json()


def delete(client: Client, pid: str, token: str | None = None) -> Any:
    return client.delete(f"/api/projects/{pid}?seen={token or ask(client, pid)['token']}")


def refused_with(client: Client, pid: str) -> list[str]:
    """Why both the question and the deletion are refused."""
    question = client.get(f"/api/projects/{pid}/deletion")
    attempt = client.delete(f"/api/projects/{pid}?seen=anything")
    assert (question.status_code, attempt.status_code) == (409, 409), question.text
    assert codes(question) == codes(attempt)
    return codes(question)


def worked_on(made: Studio) -> None:
    """A project with everything the app can keep: translations, a summary, a hand edit, a backup,
    a playback position, a thumbnail and files that an interrupted write leaves."""
    made.translate()
    made.engines.hears_new_words()
    assert made.rerun_to_end()[0] == "done"
    made.edit_first_cue("人工校對過的第一句。")
    body = {"position_s": 4.0, "duration_s": 15.0, "offset_ms": 200, "opened": True}
    assert made.client.put(f"/api/projects/{made.pid}/playback", json=body).status_code == 200
    for name in ("thumb.jpg", ".thumb.jpg.tmp", ".vst-0123456789ab.tmp.jpg", "Thumbs.db"):
        (made.live / name).write_bytes(b"x")
    (made.live / f".project.json.{'a' * 32}.tmp").write_bytes(b"x")
    (made.live / "project.json.damaged-20261209-101010-2").write_bytes(b"x")
    (made.live / ".audio.wav.partial").write_bytes(b"x")
    (made.live / ".thumb.jpg.tmp").unlink()


def test_a_deletion_says_what_is_lost_and_leaves_nothing_of_the_project(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        worked_on(made)
        data = made.root.parent
        exported = data / "exports" / "talk.zh-TW.burned.mp4"
        exported.parent.mkdir(exist_ok=True)
        exported.write_bytes(b"an export")

        found = ask(made.client, made.pid)

        assert found["video_path"] == str(made.video)
        assert found["video_exists"] is True
        assert found["readable"] is True
        assert found["subtitle_langs"] == ["zh-TW"]
        assert found["edited_lines"] == 1
        assert found["summary_langs"] == ["zh-TW"]
        assert found["backup"]["langs"] == ["zh-TW"]
        assert found["pending_rerun"] is False
        assert found["kept"] == []
        assert found["linked_to"] is None

        response = delete(made.client, made.pid, found["token"])

        assert response.json() == {"unfinished": None}
        assert list(made.root.iterdir()) == []
        assert made.video.read_bytes() == VIDEO_BYTES
        assert exported.read_bytes() == b"an export"
        assert listed(made.client) == NOTHING
        for url in ("", "/playback", "/deletion", "/subtitles", "/summary", "/thumbnail"):
            assert made.client.get(f"/api/projects/{made.pid}{url}").status_code == 404, url
        late = made.client.put(f"/api/projects/{made.pid}/playback", json={"position_s": 9})
        assert late.status_code == 404
        assert list(made.root.iterdir()) == []
        assert delete(made.client, made.pid, found["token"]).status_code == 404


def test_the_same_video_imports_again_as_a_new_one(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        worked_on(made)
        delete(made.client, made.pid)

        again = made.client.post("/api/projects", json={"video_path": str(made.video)})

        assert again.status_code == 201
        assert again.json()["id"] == made.pid
        assert again.json()["previous"] is None
        assert again.json()["files"] == {}
        assert ask(made.client, made.pid)["edited_lines"] == 0


def test_the_question_counts_the_hand_edits_that_only_the_backup_has(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.edit_first_cue("人工校對過的第一句。")
        made.engines.hears_new_words()
        assert made.rerun_to_end()[0] == "done"

        found = ask(made.client, made.pid)

        assert found["edited_lines"] == 0
        assert found["backup"]["edited_lines"] == 1
        assert found["backup"]["unreadable_edits"] is False

        (made.beside("previous") / "edits.zh-TW.json").write_bytes(b"[1]")

        assert ask(made.client, made.pid)["backup"]["unreadable_edits"] is True


def test_the_question_has_the_backup_of_a_put_back_that_stopped(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.edit_first_cue("人工校對過的第一句。")
        made.engines.hears_new_words()
        assert made.rerun_to_end()[0] == "done"
        whole = ask(made.client, made.pid)["backup"]
        made.beside("previous").rename(made.beside("restore"))

        assert ask(made.client, made.pid)["backup"] == whole


def test_the_question_names_unfinished_translations_and_set_aside_copies(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        assert ask(made.client, made.pid)["unfinished_langs"] == []
        assert ask(made.client, made.pid)["set_aside"] == 0
        subs = (made.live / "subs.zh-TW.json").read_bytes()
        (made.live / "subs.ko.draft.json").write_bytes(subs)
        (made.live / "edits.zh-TW.json.damaged-20261209-101010").write_bytes(b"x")
        (made.live / "mine.damaged-20261209-101010").write_bytes(b"the person's")

        found = ask(made.client, made.pid)

        assert found["unfinished_langs"] == ["ko"]
        assert found["subtitle_langs"] == ["zh-TW"]
        assert found["set_aside"] == 1


def test_the_question_of_a_linked_folder_lists_nothing_that_stays(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.edit_first_cue("人工校對過的第一句。")
        (made.live / "subs.ko.draft.json").write_bytes(b"x")
        (made.live / "edits.zh-TW.json.damaged-20261209-101010").write_bytes(b"x")
        moved = tmp_path / "moved"
        made.live.rename(moved)
        link_to(made.live, moved)

        found = ask(made.client, made.pid)

        assert found["linked_to"] is not None
        assert found["subtitle_langs"] == []
        assert found["summary_langs"] == []
        assert found["unfinished_langs"] == []
        assert found["transcript"] is False
        assert found["edited_lines"] == 0
        assert found["set_aside"] == 0
        before = tree(moved)
        assert delete(made.client, made.pid, found["token"]).json() == {"unfinished": None}
        assert tree(moved) == before


def test_a_linked_folder_leaves_the_backup_only_the_languages_it_does_not_hold(
    tmp_path: Path,
) -> None:
    with studio(tmp_path) as made:
        made.translate(target_lang="ko")
        made.translate()
        made.engines.hears_new_words()
        assert made.rerun_to_end()[0] == "done"
        assert set(ask(made.client, made.pid)["backup"]["langs"]) == {"zh-TW", "ko"}
        moved = tmp_path / "moved"
        made.live.rename(moved)
        link_to(made.live, moved)

        found = ask(made.client, made.pid)
        assert found["linked_to"] is not None
        assert found["backup"]["langs"] == []

        # the linked folder loses its Korean subtitles, so only the backup has them now
        record = json.loads((moved / "project.json").read_text(encoding="utf-8"))
        del record["parked"]["ko"]
        (moved / "project.json").write_text(json.dumps(record), encoding="utf-8")

        assert ask(made.client, made.pid)["backup"]["langs"] == ["ko"]


def _edit_a_line(made: Studio) -> None:
    made.edit_first_cue("新的修改。")


def _save_a_file(made: Studio) -> None:
    (made.live / "mine.txt").write_bytes(b"mine")


def _lose_the_video(made: Studio) -> None:
    made.video.unlink()


@pytest.mark.parametrize(
    "change",
    [_edit_a_line, _save_a_file, _lose_the_video],
    ids=["a hand edit", "a file of the person's", "the video gone"],
)
def test_nothing_is_deleted_when_the_answer_no_longer_holds(
    tmp_path: Path, change: Callable[[Studio], object]
) -> None:
    with studio(tmp_path) as made:
        made.translate()
        token = ask(made.client, made.pid)["token"]
        change(made)
        before = tree(made.root)

        response = delete(made.client, made.pid, token)

        assert response.status_code == 409
        assert codes(response) == ["delete.changed"]
        assert tree(made.root) == before
        assert made.pid in listed(made.client)["projects"]


def test_a_deletion_needs_the_token_of_a_question(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()

        assert made.client.delete(f"/api/projects/{made.pid}").status_code == 422
        assert delete(made.client, made.pid, "0" * 24).status_code == 409
        assert made.live.is_dir()


@pytest.mark.parametrize("pid", ["..", "0" * 16, "%2e%2e%5c%2e%2e", "ABCDEF0123456789"])
def test_only_a_project_can_be_named(tmp_path: Path, pid: str) -> None:
    with studio(tmp_path) as made:
        made.translate()
        before = tree(made.root)

        response = made.client.delete(f"/api/projects/{pid}?seen=x")

        assert response.status_code in (404, 405)
        assert tree(made.root) == before
        assert made.video.is_file()


def kept_after(made: Studio) -> list[str]:
    found = ask(made.client, made.pid)
    response = delete(made.client, made.pid, found["token"])
    assert response.json() == {"unfinished": None}, response.text
    return found["kept"]


def test_files_the_app_did_not_write_stay(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.engines.hears_new_words()
        assert made.rerun_to_end()[0] == "done"
        mine = {
            made.live / "talk.zh-TW.srt": b"my export",
            made.live / "talk.zh-TW.burned.mp4": b"my burned video",
            made.live / "talk_00-00-01.000.png": b"my still",
            made.live / "notes" / "audio.wav": b"mine, in a folder of mine",
            made.beside("previous") / "talk.bilingual.zh-TW.ass": b"saved into the backup",
        }
        for path, data in mine.items():
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)

        kept = kept_after(made)

        assert sorted(kept) == sorted(
            str(p)
            for p in (
                made.live / "talk.zh-TW.srt",
                made.live / "talk.zh-TW.burned.mp4",
                made.live / "talk_00-00-01.000.png",
                made.live / "notes",
                made.beside("previous") / "talk.bilingual.zh-TW.ass",
            )
        )
        assert tree(made.root) == {
            f"{made.pid}/notes/audio.wav": b"mine, in a folder of mine",
            f"{made.pid}/talk.zh-TW.burned.mp4": b"my burned video",
            f"{made.pid}/talk.zh-TW.srt": b"my export",
            f"{made.pid}/talk_00-00-01.000.png": b"my still",
            f"{made.pid}.previous.kept-1/talk.bilingual.zh-TW.ass": b"saved into the backup",
        }
        assert listed(made.client) == NOTHING

        again = made.client.post("/api/projects", json={"video_path": str(made.video)})

        assert again.status_code == 201, again.text
        assert (again.json()["previous"], again.json()["files"]) == (None, {})
        assert (made.live / "talk.zh-TW.srt").read_bytes() == b"my export"


def test_what_stays_never_comes_back_as_a_backup_or_a_result(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        for suffix in ("previous", "restore", "ready"):
            made.beside(suffix).mkdir()
            (made.beside(suffix) / "mine.txt").write_bytes(suffix.encode())
        kept_after(made)

    with studio(tmp_path) as again:
        again.translate()

        assert again.project()["previous"] is None
        assert again.project()["rerun"] is None
        assert (again.root / f"{again.pid}.restore.kept-1" / "mine.txt").read_bytes() == b"restore"
        assert not (again.live / "mine.txt").exists()


def test_a_file_saved_while_the_folder_is_being_emptied_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with studio(tmp_path) as made:
        made.translate()
        real = project_folders._remove_folder  # pyright: ignore[reportPrivateUsage]

        def saved_just_now(folder: Path) -> None:
            if folder == made.live:
                (folder / "just-saved.srt").write_bytes(b"mine")
            real(folder)

        monkeypatch.setattr(project_folders, "_remove_folder", saved_just_now)
        response = delete(made.client, made.pid)

        assert response.json()["unfinished"] is not None
        assert (made.live / "just-saved.srt").read_bytes() == b"mine"
        assert listed(made.client) == NOTHING

        monkeypatch.undo()

    with studio_service(tmp_path) as client:
        assert listed(client) == NOTHING
    assert tree(made.root) == {f"{made.pid}/just-saved.srt": b"mine"}


def test_a_video_that_lies_in_the_data_folder_stays(tmp_path: Path) -> None:
    root = tmp_path / "data" / "projects"
    app = create_app(AppConfig(tmp_path / "data", GUARD, Engines().resolve))
    with open_client(app) as client:
        outer = tmp_path / "outer.mp4"
        outer.write_bytes(VIDEO_BYTES)
        pid = client.post("/api/projects", json={"video_path": str(outer)}).json()["id"]
        record = root / pid / "project.json"
        inside = root / pid / "audio.wav"
        inside.write_bytes(b"the person's only recording")
        raw = json.loads(record.read_text("utf-8"))
        record.write_text(json.dumps(raw | {"video_path": str(inside)}), "utf-8")

        found = ask(client, pid)
        delete(client, pid, found["token"])

        assert found["kept"] == [str(inside)]
        assert tree(root) == {f"{pid}/audio.wav": b"the person's only recording"}


def link_to(link: Path, target: Path) -> None:
    """A second name for `target`: a junction on Windows, which needs no right, else a symlink."""
    if sys.platform == "win32":
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=False)
        if done.returncode != 0:
            pytest.skip("cannot make a junction")
    else:
        link.symlink_to(target, target_is_directory=True)


def precious(tmp_path: Path) -> tuple[Path, dict[str, bytes]]:
    folder = tmp_path / "precious"
    folder.mkdir()
    for name in ("audio.wav", "project.json", "talk.mp4", "zh-TW.srt"):
        (folder / name).write_bytes(f"precious {name}".encode())
    return folder, tree(folder)


@pytest.mark.parametrize("suffix", ["", "previous", "restore", "discard", "rerun", "ready"])
def test_a_folder_that_is_a_link_loses_only_the_link(tmp_path: Path, suffix: str) -> None:
    folder, before = precious(tmp_path)
    with studio(tmp_path) as made:
        made.translate()
        link = made.beside(suffix) if suffix else made.live
        if not suffix:
            moved = tmp_path / "moved"
            made.live.rename(moved)
            before = tree(moved)
            folder = moved
        link_to(link, folder)

        found = ask(made.client, made.pid)
        response = delete(made.client, made.pid, found["token"])

        assert response.json() == {"unfinished": None}, response.text
        assert (found["linked_to"] is not None) == (suffix == "")
        assert tree(folder) == before
        assert not os.path.lexists(link)
        assert list(made.root.iterdir()) == []


@pytest.mark.parametrize("name", ["mine", "audio.wav", "thumb.jpg"])
def test_a_link_inside_a_project_is_never_followed(tmp_path: Path, name: str) -> None:
    folder, before = precious(tmp_path)
    with studio(tmp_path) as made:
        made.translate()
        (made.live / name).unlink(missing_ok=True)
        link_to(made.live / name, folder)

        response = delete(made.client, made.pid)

        assert response.json() == {"unfinished": None}, response.text
        assert tree(folder) == before
        assert listed(made.client) == NOTHING


class Died(BaseException):
    """Stands for the process ending between two file operations."""


def _dies_after(monkeypatch: pytest.MonkeyPatch, steps: int) -> Callable[[], bool]:
    """Let `steps` removals and renames of a deletion happen, then end it. Returns whether it
    got that far."""
    left = [steps]
    died: list[bool] = []

    def counted(real: Callable[..., Any]) -> Callable[..., Any]:
        def act(*args: Any) -> Any:
            if left[0] == 0:
                died.append(True)
                raise Died
            left[0] -= 1
            return real(*args)

        return act

    for name in ("_remove_file", "_remove_folder", "_set_apart", "_remove_link"):
        monkeypatch.setattr(project_folders, name, counted(getattr(project_folders, name)))
    return lambda: bool(died)


def test_a_death_at_any_step_leaves_the_video_whole_or_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every number of finished steps in turn, until a deletion no longer reaches it."""
    steps = 0
    while True:
        home = tmp_path / str(steps)
        home.mkdir()
        with studio(home) as made:
            worked_on(made)
            (made.live / "mine.txt").write_bytes(b"mine")
            (made.beside("previous") / "mine.txt").write_bytes(b"mine too")
            token = ask(made.client, made.pid)["token"]
            died = _dies_after(monkeypatch, steps)
            state = made.client.app.state
            library = Library(
                state.projects,
                state.jobs,
                state.queue,
                state.burns,
                state.problems,
                state.playlists,
            )
            try:
                library.delete(made.pid, token)
            except Died:
                pass
            reached = died()
            monkeypatch.undo()
            assert listed(made.client) == NOTHING, steps

        app = create_app(AppConfig(home / "data", GUARD, Engines().resolve))
        with open_client(app) as client:
            assert listed(client) == NOTHING, steps
            assert client.get("/api/problems").json()["problems"] == [], steps
        assert tree(home / "data" / "projects") == {
            f"{made.pid}/mine.txt": b"mine",
            f"{made.pid}.previous.kept-1/mine.txt": b"mine too",
        }, steps
        assert made.video.read_bytes() == VIDEO_BYTES
        if not reached:
            break
        steps += 1
    assert steps > 10


def test_a_death_before_the_marker_leaves_the_video_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with studio(tmp_path) as made:
        worked_on(made)
        token = ask(made.client, made.pid)["token"]
        before = tree(made.root)

        def full(*_: Any) -> None:
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(project_folders, "write_text_file", full)
        response = delete(made.client, made.pid, token)

        assert response.status_code >= 500
        assert tree(made.root) == before
        assert made.pid in listed(made.client)["projects"]


def _held(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    real = project_folders._remove_file  # pyright: ignore[reportPrivateUsage]

    def remove(path: Path) -> None:
        if path.name == name:
            raise PermissionError(13, "open in another program", str(path))
        real(path)

    monkeypatch.setattr(project_folders, "_remove_file", remove)


@pytest.mark.parametrize("where", ["live", "previous"])
def test_a_held_file_leaves_the_video_gone_and_is_removed_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    with studio(tmp_path) as made:
        worked_on(made)
        held = "playback.json" if where == "previous" else "segments.json"
        _held(monkeypatch, held)

        response = delete(made.client, made.pid)

        assert response.status_code == 200
        assert [n["code"] for n in response.json()["unfinished"]["error_notices"]] == [
            "delete.unfinished"
        ]
        assert listed(made.client) == NOTHING
        assert made.client.get(f"/api/projects/{made.pid}").status_code == 404
        again = made.client.post("/api/projects", json={"video_path": str(made.video)})
        assert again.status_code == 409
        assert codes(again) == ["delete.unfinished"]

    with studio_service(tmp_path) as client:
        [problem] = client.get("/api/problems").json()["problems"]
        assert problem["message_notices"][0]["code"] == "delete.unfinished"

    monkeypatch.undo()
    with studio_service(tmp_path) as client:
        assert client.get("/api/problems").json()["problems"] == []
    assert list((tmp_path / "data" / "projects").iterdir()) == []


def studio_service(tmp_path: Path) -> Client:
    return open_client(create_app(AppConfig(tmp_path / "data", GUARD, Engines().resolve)))


def _disk_full(*_: object) -> None:
    raise OSError(errno.ENOSPC, "No space left on device")


def _database_full(*_: object) -> list[str]:
    raise sqlite3.OperationalError("database or disk is full")


@pytest.mark.parametrize(
    ("owner", "name", "fails"),
    [(damaged, "write_text_file", _disk_full), (QueueStore, "drop_project", _database_full)],
    ids=["problem-log", "queue"],
)
def test_a_full_disk_after_the_video_is_gone_fails_neither_the_delete_nor_a_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    owner: object,
    name: str,
    fails: Callable[..., object],
) -> None:
    with studio(tmp_path) as made:
        worked_on(made)
        state = made.client.app.state
        state.problems.add(
            notices.PROJECT_SET_ASIDE(file=str(made.live / "project.json"), moved="x")
        )
        token = ask(made.client, made.pid)["token"]
        monkeypatch.setattr(owner, name, fails)

        response = delete(made.client, made.pid, token)

        assert response.status_code == 200, response.text
        assert listed(made.client) == NOTHING

    with studio_service(tmp_path) as client:
        assert listed(client) == NOTHING

    monkeypatch.undo()
    with studio_service(tmp_path) as client:
        assert client.get("/api/queue").json()["items"] == []
    assert list((tmp_path / "data" / "projects").iterdir()) == []


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to remove an open file")
def test_a_file_another_program_holds_open_is_removed_once_it_is_closed(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        with (made.live / "audio.wav").open("rb"):
            response = delete(made.client, made.pid)
            assert response.json()["unfinished"] is not None
            assert listed(made.client) == NOTHING

        again = made.client.post("/api/projects", json={"video_path": str(made.video)})

        assert again.status_code == 201
        assert again.json()["files"] == {}
        assert not made.beside("delete").exists()


@pytest.mark.parametrize("damage", [b"not json", b'{"schema_version": 999, "video_path": "V"}'])
def test_a_record_that_cannot_be_read_is_listed_and_can_be_deleted(
    tmp_path: Path, damage: bytes
) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.edit_first_cue("修改。")
        (made.live / "project.json").write_bytes(
            damage.replace(b'"V"', json.dumps(str(made.video)).encode())
        )

        body = made.client.get("/api/projects").json()
        found = ask(made.client, made.pid)
        response = delete(made.client, made.pid, found["token"])

        [shown] = body["unreadable"]
        assert shown["id"] == made.pid
        assert shown["title"] == ("talk" if b"video_path" in damage else made.pid)
        assert found["readable"] is False
        assert found["subtitle_langs"] == ["zh-TW"]
        assert found["edited_lines"] == 1
        assert response.json() == {"unfinished": None}
        assert listed(made.client) == NOTHING
        assert list(made.root.iterdir()) == []
        assert made.video.read_bytes() == VIDEO_BYTES


def test_a_video_that_is_gone_can_be_deleted(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.video.unlink()

        found = ask(made.client, made.pid)
        delete(made.client, made.pid, found["token"])

        assert found["video_exists"] is False
        assert listed(made.client) == NOTHING


def test_an_unfinished_video_can_be_deleted(tmp_path: Path) -> None:
    engines = Engines(fail_translation_into="zh-TW")
    with studio(tmp_path, engines) as made:
        job = made.client.post(f"/api/projects/{made.pid}/jobs", json={}).json()
        wait(made.client, job["id"], "failed")
        assert listed(made.client)["unfinished"] == [made.pid]

        found = ask(made.client, made.pid)
        delete(made.client, made.pid, found["token"])

        assert (found["subtitle_langs"], found["transcript"]) == ([], True)
        assert listed(made.client) == NOTHING
        assert list(made.root.iterdir()) == []


def wait(client: Client, job_id: str, status: str) -> None:
    deadline = time.monotonic() + 10
    while client.get(f"/api/jobs/{job_id}").json()["status"] != status:
        assert time.monotonic() < deadline
        time.sleep(0.01)


@pytest.mark.parametrize("rerun", [False, True], ids=["a run", "a rerun"])
def test_a_running_or_waiting_job_is_a_refusal(tmp_path: Path, rerun: bool) -> None:
    with studio(tmp_path) as made:
        made.translate()
        other = tmp_path / "other.mp4"
        other.write_bytes(VIDEO_BYTES)
        pid = made.client.post("/api/projects", json={"video_path": str(other)}).json()["id"]
        made.engines.hold_asr = True
        made.engines.hears_new_words()
        if rerun:
            running, behind = made.pid, pid
            first = made.rerun()
        else:
            running, behind = pid, made.pid
            first = made.client.post(f"/api/projects/{running}/jobs", json={}).json()
        assert made.engines.in_asr.wait(10)
        waiting = made.client.post(f"/api/projects/{behind}/jobs", json={}).json()

        assert waiting["status"] == "queued"
        assert refused_with(made.client, running) == ["delete.jobActive"]
        assert refused_with(made.client, behind) == ["delete.jobActive"]
        assert (made.root / running).is_dir()
        assert (made.root / behind).is_dir()

        made.engines.hold_asr = False
        wait(made.client, first["id"], "done")
        wait(made.client, waiting["id"], "done")
        assert delete(made.client, made.pid).json() == {"unfinished": None}


def test_a_video_the_batch_has_not_finished_is_refused(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        made.client.post("/api/queue/pause")
        added = made.client.post("/api/queue/items", json={"items": [{"path": str(made.video)}]})
        item = added.json()["added"][0]["id"]

        assert refused_with(made.client, made.pid) == ["delete.inBatch"]
        made.client.post(f"/api/queue/items/{item}/pause")
        assert refused_with(made.client, made.pid) == ["delete.inBatch"]
        made.client.post(f"/api/queue/items/{item}/cancel")

        found = ask(made.client, made.pid)
        response = delete(made.client, made.pid, found["token"])

        assert found["batch_rows"] == 1
        assert response.json() == {"unfinished": None}
        assert made.client.get("/api/queue").json()["items"] == []


def test_the_rows_of_other_videos_stay_in_the_batch(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        other = tmp_path / "other.mp4"
        other.write_bytes(VIDEO_BYTES)
        made.client.post("/api/queue/pause")
        made.client.post(
            "/api/queue/items", json={"items": [{"path": str(made.video)}, {"path": str(other)}]}
        )
        mine, theirs = made.client.get("/api/queue").json()["items"]
        made.client.post(f"/api/queue/items/{mine['id']}/cancel")

        delete(made.client, made.pid)

        assert [i["id"] for i in made.client.get("/api/queue").json()["items"]] == [theirs["id"]]


def test_a_running_burn_of_the_video_is_a_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = threading.Event()

    def burn(self: BurnBook, job: BurnJob, *_: Any) -> None:
        release.wait(10)
        self._finish(job, "done")  # pyright: ignore[reportPrivateUsage]

    monkeypatch.setattr(BurnBook, "_run", burn)

    def duration(_: Path) -> float:
        return 15.0

    monkeypatch.setattr("backend.api.player.probe_duration_s", duration)
    with studio(tmp_path) as made:
        made.translate()
        started = made.client.post(f"/api/projects/{made.pid}/burn", json={})
        assert started.status_code == 202, started.text

        assert refused_with(made.client, made.pid) == ["delete.burning"]
        assert made.live.is_dir()

        release.set()
        deadline = time.monotonic() + 10
        while made.client.get(f"/api/burns/{started.json()['id']}").json()["state"] != "done":
            assert time.monotonic() < deadline
            time.sleep(0.01)
        assert delete(made.client, made.pid).json() == {"unfinished": None}


def test_a_job_asked_for_before_a_deletion_does_not_start_after_it() -> None:
    book = JobBook()

    def gone() -> None:
        raise LookupError("deleted")

    with pytest.raises(LookupError):
        book.start(Job("0" * 16), lambda job: pytest.fail("ran"), gone)

    assert not book.busy()
    book.shutdown()


def test_a_cue_save_that_loses_to_a_delete_is_told_the_video_is_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with studio(tmp_path) as made:
        made.translate()
        url = f"/api/projects/{made.pid}/subtitles?target_lang=zh-TW"
        cues = made.client.get(f"{url}&format=json").json()["cues"]
        cues[0]["zh"] = "太晚的修改。"
        book = made.client.app.state.jobs
        real = book.exclusive
        deleted: list[int] = []

        @contextmanager
        def after_the_delete(pid: str) -> Generator[str | None]:
            if not deleted:
                deleted.append(0)
                deleted[0] = delete(made.client, made.pid).status_code
            with real(pid) as busy:
                yield busy

        monkeypatch.setattr(book, "exclusive", after_the_delete)

        response = made.client.put(url, json={"cues": cues})

        assert deleted == [200]
        assert (response.status_code, codes(response)) == (404, ["player.unknownProject"])
        assert list(made.root.iterdir()) == []


def test_a_thumbnail_still_being_made_leaves_nothing_of_a_deleted_video(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with studio(tmp_path) as made:
        made.translate()
        answers: list[Any] = []

        def slow(video: Path, at_s: float, out: Path) -> None:
            with out.open("wb") as writing:
                answers.append(delete(made.client, made.pid).json())
                writing.write(b"a late picture")

        monkeypatch.setattr(render, "thumbnail", slow)

        response = made.client.get(f"/api/projects/{made.pid}/thumbnail")

        assert answers == [{"unfinished": None}]
        assert response.status_code == 404, response.text
        assert list(made.root.iterdir()) == []


def test_a_video_is_never_looked_at_while_the_folders_are_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A video on a share that is gone answers after a long time, and nothing may wait with it."""
    real = os.stat
    free: list[bool] = []

    def can_lock() -> None:
        got = project_folders.LOCK.acquire(timeout=0.2)
        if got:
            project_folders.LOCK.release()
        free.append(got)

    def stat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        if str(path) == str(tmp_path / "talk.mp4"):
            other = threading.Thread(target=can_lock)
            other.start()
            other.join()
        return real(path, *args, **kwargs)

    with studio(tmp_path) as made:
        worked_on(made)
        monkeypatch.setattr(os, "stat", stat)
        found = ask(made.client, made.pid)
        _held(monkeypatch, "segments.json")
        assert delete(made.client, made.pid, found["token"]).status_code == 200
    monkeypatch.undo()
    monkeypatch.setattr(os, "stat", stat)
    with studio_service(tmp_path):
        pass

    assert free
    assert all(free), free
    assert list((tmp_path / "data" / "projects").iterdir()) == []


def test_a_problem_about_a_deleted_video_goes_with_it(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.translate()
        (made.live / "project.json").write_bytes(b"not json")
        other = tmp_path / "other.mp4"
        other.write_bytes(VIDEO_BYTES)
        theirs = made.client.post("/api/projects", json={"video_path": str(other)}).json()["id"]
        (made.root / theirs / "project.json").write_bytes(b"not json")
        (made.live / "subs.zh-TW.json").unlink()
        (made.live / "bilingual.ass").unlink()
        for video in (made.video, other):
            assert made.client.post("/api/projects", json={"video_path": str(video)}).is_success
        assert len(made.client.get("/api/problems").json()["problems"]) == 2

        delete(made.client, made.pid)

        [left] = made.client.get("/api/problems").json()["problems"]
        assert theirs in left["message_notices"][0]["params"]["file"]
