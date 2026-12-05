"""How files are named to the speech programs, whose folders may be named in any script.

On Windows whisper-cli reads its command line in the system code page and then takes the model
path as UTF-8, so a Chinese folder crashes it, and it does not find one with é or Hangul. CrispASR
cannot open a non-ASCII model path. Both open a plain ASCII path below their working folder,
whatever that folder is called. Never one with a `..`: CrispASR does not find it from a folder
with é. The program's own path may be in any script."""

from __future__ import annotations

import logging
import os
import shutil
import stat
import sys
import tempfile
import time
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from backend.core.data_lock import try_lock
from backend.core.private_dir import make_private_dir

_FALLBACK_TEMP = "vst-tmp"
_WORK_PREFIX = "vst-asr-"
_IN_USE = "in-use.lock"
_UNMARKED_AGE_S = 86400.0
log = logging.getLogger(__name__)


def work_base() -> Path:
    """Where the work folders go: the temp folder, or the root of its drive when a Windows user
    name puts the temp folder out of ASCII."""
    temp = Path(tempfile.gettempdir())
    return temp if str(temp).isascii() else Path(temp.anchor)


@contextmanager
def ascii_temp_dir(otherwise: Path | None = None) -> Generator[Path]:
    """A fresh work folder with a plain ASCII path where one can be made, which other accounts
    cannot open, at the root of a drive too. It is marked as in use until this ends, and then
    removed.

    It is made in `work_base()`. When the root of the drive cannot be written, it is made in
    `otherwise`, or in the system temp folder after all."""
    work = _make_work_dir(otherwise)
    try:
        with (work / _IN_USE).open("wb") as mark:
            try_lock(mark.fileno())
            yield work
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _make_work_dir(otherwise: Path | None) -> Path:
    base, temp = work_base(), Path(tempfile.gettempdir())
    try:
        return make_private_dir(_WORK_PREFIX, base)
    except OSError as exc:
        if base == temp:
            raise
        log.warning("cannot use %s for work files: %s", base, exc)
    return make_private_dir(_WORK_PREFIX, otherwise or temp)


def _abandoned(folder: Path) -> bool:
    """Whether no running process works in `folder`. A folder of another account cannot be opened
    and counts as in use."""
    try:
        found = folder.lstat()
        # A link or a junction is not a folder this made.
        if getattr(found, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
        if not stat.S_ISDIR(found.st_mode):
            return False
        try:
            with (folder / _IN_USE).open("r+b") as mark:
                return try_lock(mark.fileno())
        except FileNotFoundError:
            # Made by an earlier version, or this very moment: only age tells them apart.
            return time.time() - found.st_mtime > _UNMARKED_AGE_S
    except OSError:
        return False


def clear_abandoned_work() -> None:
    """Remove the work folders of runs that ended without tidying up: they hold the audio of
    videos. Earlier versions put theirs in `vst-tmp` at the root of the drive. A temp folder that
    is not plain ASCII holds some when the root refused them."""
    temp, base = Path(tempfile.gettempdir()), work_base()
    places = [temp] if base == temp else [base, base / _FALLBACK_TEMP, temp]
    for place in places:
        for folder in place.glob(f"{_WORK_PREFIX}*"):
            if _abandoned(folder):
                log.info("removing %s, left by a run that did not finish", folder)
                shutil.rmtree(folder, ignore_errors=True)


def _working_folder(files: Sequence[Path]) -> Path | None:
    """Where a program has to be started to be given `files`: None, for anywhere, when they are
    all plain ASCII, else the folder that holds the ones that are not."""
    parents = [file.absolute().parent for file in files if not str(file).isascii()]
    if not parents:
        return None
    try:
        return Path(os.path.commonpath(parents))
    except ValueError:
        return parents[0]


def _argument(path: Path, folder: Path | None) -> str | None:
    """`path` as a program started in `folder` can be given it, or None when it cannot be."""
    if folder is not None:
        path = path.absolute()
    if str(path).isascii():
        return str(path)
    if folder is None or not path.is_relative_to(folder):
        return None
    below = str(path.relative_to(folder))
    return below if below.isascii() else None


def unopenable(files: Sequence[Path]) -> Path | None:
    """The first of `files` that no working folder lets a speech program open, or None. It is
    one with a non-ASCII name of its own, which no file the app downloads has. Always None off
    Windows, where a program is given such a path as it is."""
    if sys.platform != "win32":
        return None
    folder = _working_folder(files)
    return next((file for file in files if _argument(file, folder) is None), None)


@dataclass(frozen=True, slots=True)
class Launch:
    folder: Path | None
    """The working folder to start the program in, or None to leave it as it is."""
    work: Path
    """A fresh folder for the program's outputs."""
    inputs: tuple[Path, ...]
    """Each wav where it is, or its copy in `work` when the program could not open it there."""
    files: tuple[Path, ...]

    def command(self, command: Sequence[str], outputs: Sequence[Path] = ()) -> list[str]:
        """`command` with every path of the model files, the inputs and `outputs` (files in
        `work`) written as the program can open it from `folder`."""
        if self.folder is None:
            return list(command)
        names: Mapping[str, str | None] = {
            str(path): _argument(path, self.folder)
            for path in (*self.files, *self.inputs, *outputs)
        }
        return [names.get(part) or part for part in command]


@contextmanager
def launch(files: Sequence[Path], wavs: Sequence[Path]) -> Generator[Launch]:
    """Everything needed to start a speech program on its model `files`, which `unopenable` has
    passed, and on `wavs`."""
    folder = _working_folder(files)
    with ascii_temp_dir(folder) as work:
        if folder is None and not str(work).isascii():
            folder = work
        inputs: list[Path] = []
        for index, wav in enumerate(wavs):
            if _argument(wav, folder) is None:
                copy = work / f"i{index:05d}.wav"
                shutil.copyfile(wav, copy)
                wav = copy
            inputs.append(wav)
        yield Launch(folder, work, tuple(inputs), tuple(files))
