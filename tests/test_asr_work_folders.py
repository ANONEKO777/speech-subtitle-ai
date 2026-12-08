"""The folders the speech engines work in, which hold the audio of the person's videos."""

from __future__ import annotations

import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from backend.engines import paths
from backend.engines.paths import ascii_temp_dir, clear_abandoned_work


@pytest.fixture
def temp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "temp"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(folder))
    return folder


def icacls(*args: str) -> None:
    subprocess.run(["icacls", *args], capture_output=True, check=True)  # noqa: S603, S607


def admitted(path: Path, scratch: Path) -> set[str]:
    """The accounts the permissions of `path` name, as SDDL writes them."""
    saved = scratch / "acl.txt"
    icacls(str(path), "/save", str(saved))
    return set(re.findall(r";;;([^)]+)\)", saved.read_bytes().decode("utf-16")))


def open_to_this_account_alone(path: Path, scratch: Path) -> bool:
    if sys.platform != "win32":
        return stat.S_IMODE(path.stat().st_mode) == 0o700
    return admitted(path, scratch) == {"SY", "BA", "OW"}


def admit_everyone(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """On Windows, let every account read what is made in `folder`, a folder of the test's own,
    and make `os.mkdir` ignore its mode, as CPython does there before 3.11.10, which the installer
    may be built with."""
    if sys.platform != "win32":
        return
    icacls(str(folder), "/grant", "*S-1-1-0:(OI)(CI)R")
    real = os.mkdir

    def mkdir_without_mode(path: str, mode: int = 0o777) -> None:
        real(path)

    monkeypatch.setattr(os, "mkdir", mkdir_without_mode)


def test_a_work_folder_is_open_to_this_account_alone(
    temp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admit_everyone(temp, monkeypatch)

    with ascii_temp_dir() as work:
        (work / "audio.wav").write_bytes(b"speech")
        assert work.parent == temp
        assert open_to_this_account_alone(work, tmp_path)
        if sys.platform == "win32":
            assert admitted(work / "audio.wav", tmp_path) == {"SY", "BA", "OW"}
    assert not work.exists()


def test_a_temp_folder_the_engines_cannot_open_puts_the_work_at_the_drive_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path / "王小明" / "Temp"))

    # Directly there: a folder all accounts share would belong to whoever made it first, who could
    # then move another account's work away.
    assert paths.work_base() == Path(tmp_path.anchor)


def killed_while_working(temp: Path) -> Path:
    """A work folder with audio in it, left by a process that ended without tidying up."""
    script = (
        "import os, sys, tempfile\n"
        "tempfile.tempdir = sys.argv[1]\n"
        "from backend.engines.paths import ascii_temp_dir\n"
        "with ascii_temp_dir() as work:\n"
        "    (work / 'audio.wav').write_bytes(b'speech')\n"
        "    print(work, flush=True)\n"
        "    os._exit(0)\n"
    )
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script, str(temp)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
    )
    left = Path(done.stdout.strip())
    assert (left / "audio.wav").is_file()
    return left


def test_the_next_start_removes_what_a_killed_run_left_and_nothing_in_use(temp: Path) -> None:
    left = killed_while_working(temp)
    other = temp / "someone-elses"
    other.mkdir()

    with ascii_temp_dir() as working:
        (working / "audio.wav").write_bytes(b"speech")

        clear_abandoned_work()

        assert not left.exists()
        assert (working / "audio.wav").is_file()
    assert other.is_dir()


def test_a_work_folder_that_ends_while_it_is_looked_at_does_not_stop_the_start(
    temp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def listed(folder: Path, _pattern: str) -> list[Path]:
        return [folder / "vst-asr-gone"]

    monkeypatch.setattr(Path, "glob", listed)

    clear_abandoned_work()


@pytest.mark.parametrize(("age_s", "kept"), [(60, True), (2 * 86400, False)])
def test_a_work_folder_with_no_mark_goes_only_when_it_is_old(
    temp: Path, age_s: int, kept: bool
) -> None:
    """As an earlier version left them, which marked nothing."""
    unmarked = temp / "vst-asr-abc123"
    unmarked.mkdir()
    (unmarked / "c00000.wav").write_bytes(b"speech")
    then = time.time() - age_s
    os.utime(unmarked, (then, then))

    clear_abandoned_work()

    assert unmarked.exists() is kept


def test_the_work_folder_at_the_drive_root_is_made_directly_there_and_marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path / "王小明" / "Temp"))

    with ascii_temp_dir() as work:
        assert work.parent == Path(tmp_path.anchor)
        assert (work / "in-use.lock").is_file()
        assert open_to_this_account_alone(work, tmp_path)
    assert not work.exists()


@pytest.mark.parametrize("given", [True, False])
def test_a_refused_drive_root_falls_back_to_a_marked_folder(
    given: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, temp, otherwise = tmp_path / "root", tmp_path / "王小明", tmp_path / "模型"
    for folder in (root, temp, otherwise):
        folder.mkdir()
    # A stand-in for the root, so that nothing on this machine's own drive root is looked at.
    monkeypatch.setattr(paths, "work_base", lambda: root)
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(temp))
    admit_everyone(otherwise if given else temp, monkeypatch)
    real = paths.make_private_dir

    def refusing_the_root(prefix: str, base: Path) -> Path:
        if base == root:
            raise PermissionError(13, "Access is denied", str(root))
        return real(prefix, base)

    monkeypatch.setattr(paths, "make_private_dir", refusing_the_root)
    left = temp / "vst-asr-left"
    left.mkdir()
    (left / "in-use.lock").write_bytes(b"")

    with ascii_temp_dir(otherwise if given else None) as work:
        assert work.parent == (otherwise if given else temp)
        assert open_to_this_account_alone(work, tmp_path)

        clear_abandoned_work()

        assert (work / "in-use.lock").is_file()
        assert not left.exists()
    assert not work.exists()
