"""One service per data folder: a second one must not take over the queue of the first."""

from __future__ import annotations

import json
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_api import open_client
from test_queue import QueueRig, add, make_app, options_for, states, video, wait_for

from backend.core import data_lock
from backend.core.data_lock import DataFolderInUse, DataFolderLock
from backend.core.queue_store import ItemState, QueueStore

REPO = Path(__file__).parent.parent


@pytest.fixture(autouse=True)
def no_long_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(data_lock, "WAIT_S", 0.2)


def test_a_second_service_on_the_same_data_folder_is_refused_and_takes_no_job(
    tmp_path: Path,
) -> None:
    first, second = QueueRig(), QueueRig()
    first.release.clear()
    with open_client(make_app(tmp_path, first, None)) as one:
        add(one, video(tmp_path, "talk"))
        assert first.started.wait(10)

        with pytest.raises(DataFolderInUse) as refused:
            make_app(tmp_path, second, None)

        assert str(tmp_path / "data") in str(refused.value)
        assert second.order == []
        [item] = one.get("/api/queue").json()["items"]
        assert (item["state"], item["attempts"]) == ("running", 1)
        first.release.set()
        wait_for(one, {"talk": "done"})


def test_the_data_folder_is_free_again_when_a_service_has_stopped(tmp_path: Path) -> None:
    with open_client(make_app(tmp_path, QueueRig(), None)):
        pass

    with open_client(make_app(tmp_path, QueueRig(), None)) as two:
        assert states(two) == {}


def test_a_service_waits_a_moment_for_one_that_is_still_ending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ending = DataFolderLock.acquire(tmp_path)

    def it_ends(_seconds: float) -> None:
        ending.release()

    monkeypatch.setattr(data_lock.time, "sleep", it_ends)

    DataFolderLock.acquire(tmp_path).release()


def _service(data: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "backend.main", "--user-data", str(data)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=REPO,
        timeout=60,
    )


def test_a_service_started_on_a_held_folder_ends_before_ready_and_says_why(tmp_path: Path) -> None:
    held = DataFolderLock.acquire(tmp_path)
    try:
        ran = _service(tmp_path)
    finally:
        held.release()

    assert ran.returncode != 0
    assert "READY" not in ran.stdout
    [line] = [x for x in ran.stderr.splitlines() if x.startswith("VST_NOTICE ")]
    sent = json.loads(line.removeprefix("VST_NOTICE "))
    assert sent["code"] == "service.dataInUse"
    assert sent["params"] == {"folder": str(tmp_path)}
    assert f"error: {sent['message']}" in ran.stderr
    assert not (tmp_path / "queue.db").exists()


def test_a_claim_that_loses_the_item_hands_out_nothing(tmp_path: Path) -> None:
    """Another writer takes the item between the look and the update."""
    ours, theirs = QueueStore(tmp_path / "queue.db"), QueueStore(tmp_path / "queue.db")
    added = ours.add("v.mp4", "p", options_for("zh-TW"), None, 1)
    write: Callable[..., Any] = ours._tx  # pyright: ignore[reportPrivateUsage]

    def lose_the_race(statements: Any) -> int:
        assert theirs.claim_next(2) is not None
        return write(statements)

    ours._tx = lose_the_race  # pyright: ignore[reportPrivateUsage, reportAttributeAccessIssue]

    assert ours.claim_next(3) is None
    [item] = theirs.items()
    assert (item.id, item.state, item.attempts) == (added.id, ItemState.RUNNING, 1)
    ours.close()
    theirs.close()


def test_a_read_only_lock_file_still_locks_the_folder(tmp_path: Path) -> None:
    lock = tmp_path / data_lock.LOCK_FILE
    lock.write_bytes(b"")
    lock.chmod(stat.S_IREAD)
    try:
        held = DataFolderLock.acquire(tmp_path)
        try:
            with pytest.raises(DataFolderInUse):
                DataFolderLock.acquire(tmp_path)
        finally:
            held.release()
        DataFolderLock.acquire(tmp_path).release()
    finally:
        lock.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_a_lock_file_that_cannot_be_opened_ends_the_service_with_a_reason(tmp_path: Path) -> None:
    (tmp_path / data_lock.LOCK_FILE).mkdir()

    ran = _service(tmp_path)

    assert ran.returncode == 2
    assert "Traceback" not in ran.stderr
    [line] = [x for x in ran.stderr.splitlines() if x.startswith("VST_NOTICE ")]
    assert json.loads(line.removeprefix("VST_NOTICE "))["code"] == "service.dataUnusable"
