"""Windows refuses to rename a folder while any program has a file inside it open. Something does
that to a program folder that was unpacked a moment ago, and lets go again, so the move into place
waits for it. These tests hold a real handle."""

import sys
import threading
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import IO

import pytest

from backend.manager import download
from backend.manager.download import DownloadError, Item, Job, Plan

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="only Windows refuses to rename a folder with an open file"
)

PROGRAM = "Release/tool.exe"
LIBRARY = "Release/big.dll"


def runtime_plan(tmp_path: Path) -> Plan:
    archive = tmp_path / "rt.zip"
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr(PROGRAM, b"new program")
        out.writestr(LIBRARY, b"new library")
    item = Item("https://example.invalid/rt.zip", archive, "0" * 64, archive.stat().st_size)
    return Plan("rt", (item,), unpack_to=tmp_path / "runtimes" / "rt", entry_point=PROGRAM)


class Holder:
    """Opens a file of the folder as soon as it has been unpacked, as a program that reads new
    files does, and keeps it open for `seconds`, or until the test ends."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.seconds: float | None = None
        self.opened = threading.Event()
        self.handles: list[IO[bytes]] = []
        self.timers: list[threading.Timer] = []
        unpacked = download.extract_archive

        def extract(archive_path: Path, into: Path, job: Job) -> None:
            unpacked(archive_path, into, job)
            self.hold(into / LIBRARY)

        monkeypatch.setattr(download, "extract_archive", extract)

    def hold(self, path: Path) -> None:
        handle = path.open("rb")
        self.handles.append(handle)
        if self.seconds is not None:
            timer = threading.Timer(self.seconds, handle.close)
            self.timers.append(timer)
            timer.start()
        self.opened.set()

    def release(self) -> None:
        for timer in self.timers:
            timer.cancel()
        for handle in self.handles:
            handle.close()


@pytest.fixture
def holder(monkeypatch: pytest.MonkeyPatch) -> Iterator[Holder]:
    found = Holder(monkeypatch)
    yield found
    found.release()


def installed_before(plan: Plan) -> Path:
    assert plan.unpack_to is not None
    (plan.unpack_to / "Release").mkdir(parents=True)
    (plan.unpack_to / PROGRAM).write_bytes(b"old program")
    return plan.unpack_to


@pytest.mark.parametrize("replacing", [False, True], ids=["first install", "replacing"])
def test_a_program_that_lets_go_after_a_moment_does_not_fail_the_install(
    tmp_path: Path, holder: Holder, replacing: bool
) -> None:
    plan = runtime_plan(tmp_path)
    folder = installed_before(plan) if replacing else plan.unpack_to
    assert folder is not None
    holder.seconds = 0.8

    download.unpack(plan, Job(plan))

    assert (folder / PROGRAM).read_bytes() == b"new program"
    assert sorted(p.name for p in folder.parent.iterdir()) == ["rt"]
    assert not plan.items[0].dest.exists()


def test_a_program_that_never_lets_go_fails_with_what_to_do_and_keeps_the_download(
    tmp_path: Path, holder: Holder, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(download, "UNPACKED_HOLD_LIMIT_S", 1.0)
    plan = runtime_plan(tmp_path)
    folder = installed_before(plan)

    with pytest.raises(DownloadError) as caught:
        download.unpack(plan, Job(plan))

    said = caught.value.failure
    assert [n.code for n in said.message_notices] == ["download.unpackHeld"]
    assert "download it again" in said.message
    assert str(folder) in said.message
    assert (folder / PROGRAM).read_bytes() == b"old program"
    assert plan.items[0].dest.is_file()

    holder.release()
    monkeypatch.undo()
    download.unpack(plan, Job(plan))
    assert (folder / PROGRAM).read_bytes() == b"new program"


def test_cancel_ends_the_wait(tmp_path: Path, holder: Holder) -> None:
    plan = runtime_plan(tmp_path)
    job = Job(plan)
    threading.Timer(0.5, job.request_cancel).start()
    began = time.monotonic()

    with pytest.raises(download.Cancelled):
        download.unpack(plan, job)

    assert time.monotonic() - began < 5
    assert plan.items[0].dest.is_file()


def test_the_app_can_still_look_at_the_runtime_while_the_move_waits(
    tmp_path: Path, holder: Holder
) -> None:
    plan = runtime_plan(tmp_path)
    folder = plan.unpack_to
    assert folder is not None
    job = Job(plan)
    worker = threading.Thread(target=lambda: _cancelled(plan, job))
    worker.start()
    try:
        assert holder.opened.wait(5)
        time.sleep(0.3)
        looked: list[bool] = []
        asking = threading.Thread(
            target=lambda: looked.append(download.recover_swap(folder, PROGRAM))
        )
        asking.start()
        asking.join(2)
        assert looked == [False]
    finally:
        job.request_cancel()
        worker.join(10)


def _cancelled(plan: Plan, job: Job) -> None:
    with pytest.raises(download.Cancelled):
        download.unpack(plan, job)


def test_a_held_program_that_is_already_installed_is_reported_at_once(tmp_path: Path) -> None:
    """The folder being replaced is held by a program that is using it, which waiting does not
    change: the person is told to close it."""
    plan = runtime_plan(tmp_path)
    folder = installed_before(plan)
    began = time.monotonic()

    with (folder / PROGRAM).open("rb"), pytest.raises(OSError) as caught:
        download.unpack(plan, Job(plan))

    assert download.is_locked(caught.value)
    assert time.monotonic() - began < 5
    assert (folder / PROGRAM).read_bytes() == b"old program"
