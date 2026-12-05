"""A project folder that cannot be used must not stop an import or the rest of a folder add."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from test_api import AUTH, open_client
from test_queue import QueueRig, make_app, video, wait_for

NEWER = b'{"schema_version": 99, "video_path": "x", "steps": {}}'
UNKNOWN_KEY = b'{"schema_version": 1, "video_path": "x", "steps": {}, "new_key": 1}'


def _project(client: Any, path: Path) -> Path:
    made = client.post("/api/projects", json={"video_path": str(path)})
    assert made.status_code == 201, made.text
    return Path(made.json()["folder"]) / "project.json"


def _codes(reply: Any) -> list[str]:
    return [n["code"] for n in reply["notices"]]


def _problem_codes(client: Any) -> list[str]:
    told = client.get("/api/problems").json()["problems"]
    return [p["message_notices"][0]["code"] for p in told]


def _queue_folder(client: Any, folder: Path, recursive: bool = False) -> Any:
    body = {"folders": [{"path": str(folder), "recursive": recursive}]}
    reply = client.post("/api/queue/items", json=body)
    assert reply.status_code == 201, reply.text
    return reply.json()


def _names(items: list[dict[str, Any]], key: str = "video_path") -> list[str]:
    return [Path(i[key]).name for i in items]


@pytest.mark.parametrize(
    "content",
    [b"", b"\x00" * 64, b"[]", b'{"video_path": "x"}', b"\xff\xfe\x00junk", b"[" * 200_000],
    ids=["empty", "zeros", "not-an-object", "no-version", "not-utf8", "too-deep"],
)
def test_a_damaged_project_file_is_moved_aside_and_the_video_imports_again(
    tmp_path: Path, content: bytes
) -> None:
    path = video(tmp_path, "talk")
    with open_client(make_app(tmp_path, QueueRig(), None)) as client:
        stored = _project(client, path)
        stored.write_bytes(content)

        again = client.post("/api/projects", json={"video_path": str(path)})

        assert again.status_code == 201, again.text
        [aside] = stored.parent.glob("project.json.damaged-*")
        assert aside.read_bytes() == content
        assert _problem_codes(client) == ["project.setAside"]
        assert client.get(f"/api/projects/{again.json()['id']}").json()["video_path"] == str(path)


@pytest.mark.parametrize("content", [NEWER, UNKNOWN_KEY], ids=["newer", "unknown-key"])
def test_a_project_file_from_another_version_is_refused_and_never_touched(
    tmp_path: Path, content: bytes
) -> None:
    path = video(tmp_path, "talk")
    with open_client(make_app(tmp_path, QueueRig(), None)) as client:
        stored = _project(client, path)
        stored.write_bytes(content)

        again = client.post("/api/projects", json={"video_path": str(path)})

        assert again.status_code == 409, again.text
        assert _codes(again.json()) == ["project.unreadable"]
        assert str(stored) in again.json()["detail"]
        assert stored.read_bytes() == content
        assert [p.name for p in stored.parent.iterdir()] == ["project.json"]


def test_one_unusable_project_does_not_stop_a_folder_add(tmp_path: Path) -> None:
    a, b, c = (video(tmp_path, name) for name in "abc")
    with open_client(make_app(tmp_path, QueueRig(), None)) as client:
        client.post("/api/queue/pause")
        _project(client, a).write_bytes(b"")
        _project(client, b).write_bytes(NEWER)

        reply = _queue_folder(client, c.parent)

        assert _names(reply["added"]) == ["a.mp4", "c.mp4"]
        [skipped] = reply["skipped"]
        assert Path(skipped["path"]).name == "b.mp4"
        assert [n["code"] for n in skipped["reason_notices"]] == ["project.unreadable"]


def test_a_queued_video_whose_project_became_unreadable_fails_with_the_reason(
    tmp_path: Path,
) -> None:
    path = video(tmp_path, "talk")
    with open_client(make_app(tmp_path, QueueRig(), None)) as client:
        client.post("/api/queue/pause")
        stored = _project(client, path)
        client.post("/api/queue/items", json={"items": [{"path": str(path)}]})
        stored.write_bytes(NEWER)

        client.post("/api/queue/resume")
        wait_for(client, {"talk": "failed"})

        [item] = client.get("/api/queue").json()["items"]
        assert [n["code"] for n in item["last_error_notices"]] == ["project.unreadable"]
        assert stored.read_bytes() == NEWER


@pytest.fixture
def private_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A subfolder that refuses to be listed, however the account is set up."""
    root = video(tmp_path, "a").parent
    private = root / "private"
    private.mkdir()
    (private / "hidden.mp4").write_bytes(b"x")
    scandir = os.scandir

    def refusing(path: Any) -> Any:
        if Path(path) == private:
            raise PermissionError(13, "Access is denied", str(path))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", refusing)
    yield private


def test_one_unreadable_subfolder_is_named_and_the_rest_is_queued(
    tmp_path: Path, private_folder: Path
) -> None:
    video(tmp_path, "z")
    with open_client(make_app(tmp_path, QueueRig(), None)) as client:
        client.post("/api/queue/pause")

        reply = _queue_folder(client, private_folder.parent, recursive=True)

        assert _names(reply["added"]) == ["a.mp4", "z.mp4"]
        [skipped] = reply["skipped"]
        assert Path(skipped["path"]) == private_folder
        assert [n["code"] for n in skipped["reason_notices"]] == ["batch.folderUnreadable"]


def test_a_folder_that_cannot_be_read_itself_adds_nothing_and_says_so(
    tmp_path: Path, private_folder: Path
) -> None:
    with open_client(make_app(tmp_path, QueueRig(), None)) as client:
        reply = _queue_folder(client, private_folder)

        assert reply["added"] == []
        assert [Path(s["path"]) for s in reply["skipped"]] == [private_folder]


def test_a_file_name_that_cannot_be_stored_is_skipped_and_the_rest_is_queued(
    tmp_path: Path,
) -> None:
    folder = video(tmp_path, "a").parent
    video(tmp_path, "z")
    try:
        (folder / "m\udc80.mp4").write_bytes(b"x")
    except (OSError, UnicodeError):
        pytest.skip("this file system takes no such name")
    with open_client(make_app(tmp_path, QueueRig(), None), AUTH) as client:
        client.post("/api/queue/pause")

        reply = _queue_folder(client, folder)

        assert _names(reply["added"]) == ["a.mp4", "z.mp4"]
        assert [[n["code"] for n in s["reason_notices"]] for s in reply["skipped"]] == [
            ["batch.badName"]
        ]
