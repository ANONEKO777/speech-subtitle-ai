from __future__ import annotations

import json
import logging
import queue
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Callable, Generator, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Protocol, cast

from backend.core import notices, process_guard, vc_runtime
from backend.core.audio import wav_duration_ms
from backend.core.data_lock import try_lock
from backend.core.model import Segment, Word
from backend.core.notices import Notice, noticed
from backend.manager.profiles import Device

ProgressCb = Callable[[float], None]

DEFAULT_TIMEOUT_BASE_S = 600.0
DEFAULT_TIMEOUT_PER_AUDIO_S = 4.0
_POLL_S = 0.05
_KILL_WAIT_S = 5.0
log = logging.getLogger(__name__)
_STDERR_TAIL_LINES = 12
_MAX_COMMAND_CHARS = 24_000
_MAX_ANNOTATION_WORDS = 4
_WORK_PREFIX = "vst-asr-"
_IN_USE = "in-use.lock"
_UNMARKED_AGE_S = 86400.0


class EngineError(Exception):
    pass


class EngineUnavailableError(EngineError):
    pass


class EngineFailedError(EngineError):
    pass


class EngineTimeoutError(EngineError):
    pass


class EngineCancelled(EngineError):
    pass


class EngineOutputError(EngineError):
    pass


class ASREngine(Protocol):
    id: str
    supports_word_timestamps: bool

    def is_available(self) -> bool: ...

    def transcribe(
        self,
        wav_path: Path,
        language: str = "en",
        progress_cb: ProgressCb | None = None,
        cancel: threading.Event | None = None,
    ) -> list[Segment]: ...

    def transcribe_many(
        self,
        wav_paths: Sequence[Path],
        language: str = "en",
        progress_cb: ProgressCb | None = None,
        cancel: threading.Event | None = None,
    ) -> list[list[Segment]]: ...


class MonotonicProgress:
    def __init__(self, durations_s: Sequence[float], callback: ProgressCb | None) -> None:
        self._durations = list(durations_s)
        self._total = sum(self._durations) or 1.0
        self._callback = callback
        self._current = -1
        self._within = 0.0
        self._last = -1.0
        self._emit(0.0)

    def start_file(self) -> None:
        self._current = min(self._current + 1, len(self._durations) - 1)
        self._within = 0.0

    def within_file(self, fraction: float) -> None:
        if self._current < 0:
            return
        self._within = min(max(fraction, self._within), 1.0)
        done = sum(self._durations[: self._current])
        self._emit((done + self._within * self._durations[self._current]) / self._total)

    def finish(self) -> None:
        self._emit(1.0)

    def _emit(self, value: float) -> None:
        value = min(value, 1.0)
        if self._callback is not None and value > self._last:
            self._last = value
            self._callback(value)


def work_base() -> Path:
    """Where the work folders go: the temp folder, or the root of its drive when CrispASR could not
    open a path under it, which a Windows user name with Chinese characters brings about."""
    temp = Path(tempfile.gettempdir())
    return temp if str(temp).isascii() else Path(temp.anchor)


@contextmanager
def ascii_temp_dir() -> Generator[Path]:
    """A fresh work folder with an ASCII path. `mkdtemp` makes it open to this account alone, at the
    root of a drive too. It is marked as in use until this ends."""
    work = Path(tempfile.mkdtemp(prefix=_WORK_PREFIX, dir=work_base()))
    try:
        with (work / _IN_USE).open("wb") as mark:
            try_lock(mark.fileno())
            yield work
    finally:
        shutil.rmtree(work, ignore_errors=True)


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
    videos. Earlier versions put theirs in `vst-tmp` at the root of the drive."""
    base = work_base()
    places = [base, base / "vst-tmp"] if base == Path(base.anchor) else [base]
    for place in places:
        for folder in place.glob(f"{_WORK_PREFIX}*"):
            if _abandoned(folder):
                log.info("removing %s, left by a run that did not finish", folder)
                shutil.rmtree(folder, ignore_errors=True)


def read_json(path: Path) -> dict[str, Any]:
    try:
        raw: object = json.loads(path.read_bytes().decode("utf-8"))
    except OSError as exc:
        absent = notices.ENGINE_OUTPUT_MISSING(file=str(path), error=str(exc))
        raise noticed(EngineOutputError, absent) from exc
    except UnicodeDecodeError as exc:
        garbled = notices.ENGINE_OUTPUT_NOT_UTF8(file=path.name, byte=str(exc.start))
        raise noticed(EngineOutputError, garbled) from exc
    except json.JSONDecodeError as exc:
        invalid = notices.ENGINE_OUTPUT_NOT_JSON(file=path.name, error=str(exc))
        raise noticed(EngineOutputError, invalid) from exc
    if not isinstance(raw, dict):
        raise noticed(EngineOutputError, notices.ENGINE_OUTPUT_NOT_OBJECT(file=path.name))
    return cast("dict[str, Any]", raw)


def strip_annotations(words: Sequence[Word]) -> list[Word]:
    kept: list[Word] = []
    index = 0
    while index < len(words):
        text = words[index].text
        if text.startswith("<|") and text.endswith("|>"):
            index += 1
            continue
        if text.startswith("["):
            stop = min(index + _MAX_ANNOTATION_WORDS, len(words))
            close = next((j for j in range(index, stop) if "]" in words[j].text), None)
            if close is not None:
                index = close + 1
                continue
        kept.append(words[index])
        index += 1
    return kept


def segment_of(words: Sequence[Word], start_ms: int, end_ms: int) -> Segment:
    return Segment(
        " ".join(w.text for w in words),
        min(start_ms, words[0].start_ms),
        max(end_ms, *(w.end_ms for w in words)),
        tuple(words),
    )


class SubprocessEngine(ABC):
    id: str
    supports_word_timestamps = True
    ascii_paths_only = False

    def __init__(
        self,
        binary: Path,
        model: Path,
        *,
        device: Device = Device.CUDA,
        timeout_s: float | None = None,
    ) -> None:
        self.binary = binary
        self.model = model
        self.device = device
        self.timeout_s = timeout_s

    def required_files(self) -> dict[str, Path]:
        return {"binary": self.binary, "model": self.model}

    @abstractmethod
    def command(
        self, inputs: Sequence[Path], output_bases: Sequence[Path], language: str
    ) -> list[str]: ...

    @abstractmethod
    def output_path(self, base: Path) -> Path: ...

    @abstractmethod
    def parse(self, output: Path, language: str = "en") -> list[Segment]: ...

    @abstractmethod
    def on_stderr_line(self, line: str, progress: MonotonicProgress) -> None: ...

    def problem(self) -> Notice | None:
        for label, path in self.required_files().items():
            if not path.is_file():
                return notices.ENGINE_FILE_MISSING[label](engine=self.id, path=str(path))
            if self.ascii_paths_only and not str(path).isascii():
                return notices.ENGINE_NON_ASCII_PATH(engine=self.id, path=str(path))
        return None

    def is_available(self) -> bool:
        return self.problem() is None

    def transcribe(
        self,
        wav_path: Path,
        language: str = "en",
        progress_cb: ProgressCb | None = None,
        cancel: threading.Event | None = None,
    ) -> list[Segment]:
        return self.transcribe_many([wav_path], language, progress_cb, cancel)[0]

    def transcribe_many(
        self,
        wav_paths: Sequence[Path],
        language: str = "en",
        progress_cb: ProgressCb | None = None,
        cancel: threading.Event | None = None,
    ) -> list[list[Segment]]:
        issue = self.problem()
        if issue is not None:
            raise noticed(EngineUnavailableError, issue)
        durations = [wav_duration_ms(wav) / 1000 for wav in wav_paths]
        progress = MonotonicProgress(durations, progress_cb)
        results: list[list[Segment]] = []
        with ascii_temp_dir() as work:
            inputs = self._stage(wav_paths, work)
            for start, stop in self.command_batches(inputs, work):
                outputs = [work / f"o{i:05d}" for i in range(start, stop)]
                command = self.command(inputs[start:stop], outputs, language)
                timeout = self.timeout_s
                if timeout is None:
                    timeout = DEFAULT_TIMEOUT_BASE_S + DEFAULT_TIMEOUT_PER_AUDIO_S * sum(
                        durations[start:stop]
                    )
                self._run(command, progress, cancel, timeout)
                results += [self.parse(self.output_path(base), language) for base in outputs]
        progress.finish()
        return results

    def _stage(self, wav_paths: Sequence[Path], work: Path) -> list[Path]:
        if not self.ascii_paths_only:
            return list(wav_paths)
        staged: list[Path] = []
        for index, wav in enumerate(wav_paths):
            if str(wav).isascii():
                staged.append(wav)
                continue
            target = work / f"i{index:05d}.wav"
            shutil.copyfile(wav, target)
            staged.append(target)
        return staged

    @staticmethod
    def command_batches(inputs: Sequence[Path], work: Path) -> Iterator[tuple[int, int]]:
        """Index ranges that each fit one Windows command line."""
        start, size = 0, 0
        for index, path in enumerate(inputs):
            cost = len(str(path)) + len(str(work)) + 24
            if index > start and size + cost > _MAX_COMMAND_CHARS:
                yield start, index
                start, size = index, 0
            size += cost
        if inputs:
            yield start, len(inputs)

    def _run(
        self,
        command: list[str],
        progress: MonotonicProgress,
        cancel: threading.Event | None,
        timeout_s: float,
    ) -> None:
        vc_runtime.require(EngineUnavailableError)
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            proc = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                creationflags=flags,
            )
        except OSError as exc:
            failed = notices.ENGINE_CANNOT_START(
                engine=self.id, program=str(self.binary), error=str(exc)
            )
            raise noticed(EngineUnavailableError, failed) from exc
        process_guard.adopt(proc)
        lines: queue.Queue[bytes | None] = queue.Queue()
        reader = threading.Thread(target=_pump, args=(proc, lines), daemon=True)
        reader.start()
        tail: deque[str] = deque(maxlen=_STDERR_TAIL_LINES)
        deadline = time.monotonic() + timeout_s
        try:
            while True:
                if cancel is not None and cancel.is_set():
                    raise EngineCancelled(f"{self.id} was cancelled")
                if time.monotonic() > deadline:
                    slow = notices.ENGINE_TIMED_OUT(engine=self.id, seconds=f"{timeout_s:g}")
                    raise noticed(EngineTimeoutError, slow)
                try:
                    raw = lines.get(timeout=_POLL_S)
                except queue.Empty:
                    continue
                if raw is None:
                    break
                line = raw.decode("utf-8", errors="backslashreplace").rstrip()
                if line:
                    tail.append(line)
                    self.on_stderr_line(line, progress)
        except BaseException:
            proc.kill()
            raise
        finally:
            try:
                proc.wait(timeout=_KILL_WAIT_S)
            except subprocess.TimeoutExpired:
                log.warning(
                    "%s: %s is still running %g s after it was killed",
                    self.id,
                    proc.pid,
                    _KILL_WAIT_S,
                )
            reader.join(timeout=_KILL_WAIT_S)
        if proc.returncode != 0:
            detail, status = " | ".join(tail), str(proc.returncode)
            ended = (
                notices.ENGINE_EXITED(engine=self.id, status=status, output=detail)
                if detail
                else notices.ENGINE_EXITED_SILENTLY(engine=self.id, status=status)
            )
            raise noticed(EngineFailedError, ended)


def _pump(proc: subprocess.Popen[bytes], lines: queue.Queue[bytes | None]) -> None:
    assert proc.stderr is not None
    for raw in iter(proc.stderr.readline, b""):
        lines.put(raw)
    lines.put(None)


_PERCENT = re.compile(r"progress\s*=\s*(\d+)\s*%")


def percent_in(line: str) -> float | None:
    match = _PERCENT.search(line)
    return int(match.group(1)) / 100 if match else None
