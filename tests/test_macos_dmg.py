"""The Mac disk image's Finder window (scripts/mac/disk_image.py). Building an image needs a Mac,
and writing the window needs the ds-store package of the `dmg` dependency group."""

from __future__ import annotations

import plistlib
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.mac import disk_image

ROOT = Path(__file__).resolve().parents[1]


def icon_record(name: str, x: int, y: int) -> bytes:
    value = struct.pack(">II", x, y) + b"\xff" * 6 + b"\x00" * 2
    head = struct.pack(">I", len(name)) + name.encode("utf-16-be")
    return head + b"Ilocblob" + struct.pack(">I", len(value)) + value


def window_record(**changes: object) -> bytes:
    window: dict[str, object] = dict.fromkeys(disk_image.HIDDEN_BARS, False)
    window["WindowBounds"] = disk_image.WINDOW_BOUNDS
    body = plistlib.dumps(window | changes, fmt=plistlib.FMT_BINARY)
    return b"bwspblob" + struct.pack(">I", len(body)) + body


def layout(app_at: tuple[int, int] = (180, 170), **window: object) -> bytes:
    return (
        window_record(**window)
        + icon_record("Applications", 480, 170)
        + icon_record(disk_image.APP_NAME, *app_at)
    )


def test_the_app_is_on_the_left_of_applications_inside_the_window() -> None:
    (app_x, app_y), (folder_x, folder_y) = (
        disk_image.ICONS[disk_image.APP_NAME],
        disk_image.ICONS["Applications"],
    )

    assert app_x < folder_x
    assert app_y == folder_y
    assert disk_image.layout_problems(layout()) == []


def test_a_settings_file_that_would_open_another_window_is_reported() -> None:
    assert disk_image.layout_problems(b"") != []
    assert disk_image.layout_problems(layout(app_at=(20, 20))) == [
        f"{disk_image.APP_NAME} is at (20, 20), not (180, 170)"
    ]
    assert disk_image.layout_problems(layout(ShowStatusBar=True)) == ["ShowStatusBar is not off"]


def test_the_written_settings_file_reads_back_as_the_wanted_window(tmp_path: Path) -> None:
    pytest.importorskip("ds_store")

    disk_image.write_layout(tmp_path / ".DS_Store")

    assert disk_image.layout_problems((tmp_path / ".DS_Store").read_bytes()) == []


class Hdiutil:
    def __init__(self, *outcomes: tuple[int, str]) -> None:
        self.outcomes, self.calls, self.waits = list(outcomes), 0, list[float]()

    def run(self, command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        code, said = self.outcomes[min(self.calls, len(self.outcomes) - 1)]
        self.calls += 1
        return subprocess.CompletedProcess(command, code, "", said)


BUSY = (1, "hdiutil: create failed - Resource busy")


def test_a_busy_hdiutil_is_run_again(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = Hdiutil(BUSY, BUSY, (0, ""))
    monkeypatch.setattr(disk_image.subprocess, "run", fake.run)

    disk_image.hdiutil("create", sleep=fake.waits.append)

    assert fake.calls == 3
    assert fake.waits == [10, 20]


def test_a_hdiutil_that_stays_busy_fails_after_a_few_tries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = Hdiutil(BUSY)
    monkeypatch.setattr(disk_image.subprocess, "run", fake.run)

    with pytest.raises(RuntimeError, match="Resource busy"):
        disk_image.hdiutil("create", sleep=fake.waits.append)

    assert fake.calls == disk_image.ATTEMPTS


def test_any_other_hdiutil_failure_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = Hdiutil((1, "hdiutil: create failed - No space left on device"))
    monkeypatch.setattr(disk_image.subprocess, "run", fake.run)

    with pytest.raises(RuntimeError, match="No space left"):
        disk_image.hdiutil("create", sleep=fake.waits.append)

    assert (fake.calls, fake.waits) == (1, [])


def test_a_mac_builds_an_image_that_passes_its_own_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    if sys.platform != "darwin" or shutil.which("SetFile") is None:
        pytest.skip("needs hdiutil and SetFile of a Mac")
    pytest.importorskip("ds_store")
    app = tmp_path / disk_image.APP_NAME
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "MacOS" / "stand-in").write_text("not a program")
    image = tmp_path / "out" / "stand-in.dmg"

    disk_image.build(app, image)

    assert disk_image.check(image) == 0, capsys.readouterr().out
