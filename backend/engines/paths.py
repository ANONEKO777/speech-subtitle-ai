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
import sys
import tempfile
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

_FALLBACK_TEMP = "vst-tmp"
_WORK_PREFIX = "vst-asr-"
log = logging.getLogger(__name__)


@contextmanager
def ascii_temp_dir(otherwise: Path | None = None) -> Generator[Path]:
    """A fresh work folder, removed afterwards, with a plain ASCII path where one can be made.

    It is in the system temp folder, or on the root of that folder's drive when a Windows user
    name puts the temp folder out of ASCII. When the root cannot be written either, it is made in
    `otherwise`, or in the system temp folder after all."""
    work = Path(_make_work_dir(otherwise))
    try:
        yield work
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _make_work_dir(otherwise: Path | None) -> str:
    temp = Path(tempfile.gettempdir())
    if str(temp).isascii():
        return tempfile.mkdtemp(prefix=_WORK_PREFIX, dir=temp)
    root = Path(temp.anchor) / _FALLBACK_TEMP
    try:
        root.mkdir(exist_ok=True)
        return tempfile.mkdtemp(prefix=_WORK_PREFIX, dir=root)
    except OSError as exc:
        log.warning("cannot use %s for work files: %s", root, exc)
    return tempfile.mkdtemp(prefix=_WORK_PREFIX, dir=otherwise or temp)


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
