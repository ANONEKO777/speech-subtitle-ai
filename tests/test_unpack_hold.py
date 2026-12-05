"""Windows refuses to rename a folder while any program has a file inside it open. Something does
that to a program folder that was unpacked a moment ago, and lets go again, so the move into place
waits for it. These tests hold a real handle."""

import subprocess
import sys
import threading
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import IO

import pytest
from download_support import wait_until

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


def unpacking(plan: Plan) -> Job:
    """A job at the step in which the runner unpacks."""
    job = Job(plan)
    job.try_start()
    job.move(download.JobState.EXTRACTING)
    return job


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

    download.unpack(plan, unpacking(plan))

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
        download.unpack(plan, unpacking(plan))

    said = caught.value.failure
    assert [n.code for n in said.message_notices] == ["download.unpackHeld"]
    assert "download it again" in said.message
    assert str(folder) in said.message
    assert (folder / PROGRAM).read_bytes() == b"old program"
    assert plan.items[0].dest.is_file()

    holder.release()
    monkeypatch.undo()
    download.unpack(plan, unpacking(plan))
    assert (folder / PROGRAM).read_bytes() == b"new program"


def test_cancel_ends_the_wait(tmp_path: Path, holder: Holder) -> None:
    plan = runtime_plan(tmp_path)
    job = unpacking(plan)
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
    job = unpacking(plan)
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
        download.unpack(plan, unpacking(plan))

    assert download.is_locked(caught.value)
    assert time.monotonic() - began < 5
    assert (folder / PROGRAM).read_bytes() == b"old program"


def test_a_passing_look_at_the_installed_program_does_not_end_the_wait(
    tmp_path: Path, holder: Holder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A try that waits for the new files moves the installed folder aside and back. Something that
    opens it between two tries is not a program that was using it."""
    holder.seconds = 1.0
    plan = runtime_plan(tmp_path)
    folder = installed_before(plan)
    swap = download._swap_once
    looked: list[Path] = []

    def swap_then_look(staging: Path, installed: Path) -> None:
        try:
            swap(staging, installed)
        except PermissionError:
            if not looked:
                looked.append(installed / PROGRAM)
                handle = looked[0].open("rb")
                timer = threading.Timer(0.5, handle.close)
                holder.handles.append(handle)
                holder.timers.append(timer)
                timer.start()
            raise

    monkeypatch.setattr(download, "_swap_once", swap_then_look)

    download.unpack(plan, unpacking(plan))

    assert looked
    assert (folder / PROGRAM).read_bytes() == b"new program"


def test_a_job_says_that_it_waits_for_the_new_files_and_then_that_it_unpacks_again(
    tmp_path: Path, holder: Holder
) -> None:
    holder.seconds = 1.5
    plan = runtime_plan(tmp_path)
    job = unpacking(plan)
    worker = threading.Thread(target=lambda: download.unpack(plan, job))
    worker.start()

    wait_until(lambda: job.snapshot().state is download.JobState.HELD, 5)
    worker.join(10)

    assert job.snapshot().state is download.JobState.EXTRACTING


def test_a_second_try_while_the_first_unpacked_copy_is_still_held_says_why(
    tmp_path: Path, holder: Holder, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(download, "UNPACKED_HOLD_LIMIT_S", 1.0)
    plan = runtime_plan(tmp_path)
    with pytest.raises(DownloadError):
        download.unpack(plan, unpacking(plan))

    with pytest.raises(DownloadError) as caught:
        download.unpack(plan, unpacking(plan))

    assert [n.code for n in caught.value.failure.message_notices] == ["download.unpackHeld"]
    holder.release()
    monkeypatch.undo()
    download.unpack(plan, unpacking(plan))
    assert plan.unpack_to is not None
    assert (plan.unpack_to / PROGRAM).read_bytes() == b"new program"


def test_a_folder_that_may_not_be_changed_is_not_waited_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = runtime_plan(tmp_path)
    assert plan.unpack_to is not None
    parent = plan.unpack_to.parent
    unpacked = download.extract_archive

    def extract_then_deny(archive_path: Path, into: Path, job: Job) -> None:
        unpacked(archive_path, into, job)
        icacls(parent, "/deny", "*S-1-1-0:(AD)")

    monkeypatch.setattr(download, "extract_archive", extract_then_deny)
    began = time.monotonic()
    try:
        with pytest.raises(DownloadError) as caught:
            download.unpack(plan, unpacking(plan))
    finally:
        icacls(parent, "/remove:d", "*S-1-1-0")

    assert time.monotonic() - began < 5
    assert [n.code for n in caught.value.failure.message_notices] == ["download.writeFailed"]


def icacls(folder: Path, *change: str) -> None:
    subprocess.run(["icacls", str(folder), *change], check=True, capture_output=True)
