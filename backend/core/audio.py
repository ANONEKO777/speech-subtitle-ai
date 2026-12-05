from __future__ import annotations

import json
import logging
import os
import struct
import subprocess
import sys
import threading
import time
import wave
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from backend.core import notices, process_guard
from backend.core.notices import noticed
from backend.core.subtitle_io import read_text_file, write_text_file

SAMPLE_RATE = 16_000
TOOL_DIR_ENV = "VST_FFMPEG_DIR"
HOMEBREW_DIRS = ("/opt/homebrew/bin", "/usr/local/bin")
"""Where Homebrew puts programs. A desktop app does not get the shell's PATH, so on a Mac
these are looked in after PATH."""
DEFAULT_EXTRACT_TIMEOUT_S = 1800.0

_STAMP_VERSION = 1
_STDERR_TAIL_CHARS = 1500
_POLL_S = 0.1
_PROBE_TIMEOUT_S = 60.0
_CLIP_TIMEOUT_S = 30.0
_CLIP_WORKERS = 4

log = logging.getLogger(__name__)


class AudioError(Exception):
    pass


class NoAudioStreamError(AudioError):
    pass


class ExtractCancelled(AudioError):
    pass


@dataclass(frozen=True, slots=True)
class ExtractResult:
    wav: Path
    duration_ms: int
    skipped: bool


def _program(folder: str, name: str) -> Path | None:
    """The program `name` in `folder`. Not `shutil.which`, which on Windows looks in the current
    folder before the one it is given: the folder of a video could then supply the ffmpeg."""
    extensions = [""]
    if sys.platform == "win32":
        named = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").lower().split(";")
        extensions = [extension for extension in named if extension]
    for extension in extensions:
        program = Path(folder) / f"{name}{extension}"
        if program.is_file() and os.access(program, os.X_OK):
            return program
    return None


def find_tool(name: str, tool_dir: Path | None = None, system: str | None = None) -> Path:
    """Look in `tool_dir`, then in `$VST_FFMPEG_DIR`, then on PATH, and on a Mac then in the
    Homebrew folders. A PATH entry that is not a full path means the current folder, or one under
    it, and is passed over. `system` is a `sys.platform` value."""
    env_dir = os.environ.get(TOOL_DIR_ENV)
    folders = [str(d) for d in (tool_dir, env_dir and Path(env_dir)) if d]
    on_path = (entry.strip('"') for entry in os.environ.get("PATH", os.defpath).split(os.pathsep))
    folders += [entry for entry in on_path if os.path.isabs(entry)]
    mac = (sys.platform if system is None else system) == "darwin"
    if mac:
        folders += HOMEBREW_DIRS
    for folder in folders:
        if found := _program(folder, name):
            return found
    missing = notices.TOOL_MISSING_MAC if mac else notices.TOOL_MISSING
    raise noticed(AudioError, missing(tool=name, variable=TOOL_DIR_ENV))


def _run(
    command: list[str],
    what: str,
    *,
    shown: tuple[str, str] | None = None,
    timeout_s: float | None = None,
    cancel: threading.Event | None = None,
) -> subprocess.CompletedProcess[str]:
    """`shown` is the tool and the file when the window can show a timeout, which `what` then
    names as "<tool> on <file>"."""
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    deadline = None if timeout_s is None else time.monotonic() + timeout_s
    with subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
    ) as proc:
        process_guard.adopt(proc)
        try:
            while True:
                if cancel is not None and cancel.is_set():
                    raise ExtractCancelled(f"{what} was cancelled")
                wait = _POLL_S
                if deadline is not None:
                    wait = min(wait, deadline - time.monotonic())
                    if wait <= 0 and shown:
                        slow = notices.TOOL_TIMED_OUT(
                            tool=shown[0], video=shown[1], seconds=f"{timeout_s:g}"
                        )
                        raise noticed(AudioError, slow)
                    if wait <= 0:
                        raise AudioError(f"{what} did not finish in {timeout_s:g} s; stopped it")
                try:
                    out, err = proc.communicate(timeout=wait)
                except subprocess.TimeoutExpired:
                    continue
                return subprocess.CompletedProcess(command, proc.returncode, out, err)
        except BaseException:
            proc.kill()
            raise


def _stamp_path(wav: Path) -> Path:
    return wav.with_name(wav.name + ".src.json")


def _source_stamp(video: Path) -> dict[str, int]:
    stat = video.stat()
    return {"version": _STAMP_VERSION, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def _wav_layout(wav: Path) -> tuple[int, int]:
    """Frame count and the file size the header promises, for a 16 kHz mono 16-bit wav."""
    try:
        with wave.open(str(wav), "rb") as reader:
            if (reader.getframerate(), reader.getnchannels(), reader.getsampwidth()) != (
                SAMPLE_RATE,
                1,
                2,
            ):
                raise noticed(AudioError, notices.WAV_WRONG_FORMAT(file=str(wav)))
            frames = reader.getnframes()
        with wav.open("rb") as handle:
            handle.seek(12)
            while len(header := handle.read(8)) == 8:
                chunk_id, size = struct.unpack("<4sI", header)
                if chunk_id == b"data":
                    return frames, handle.tell() + size
                handle.seek(size + (size & 1), os.SEEK_CUR)
    except (wave.Error, EOFError, struct.error) as exc:
        unreadable = notices.WAV_UNREADABLE(file=str(wav), error=str(exc))
        raise noticed(AudioError, unreadable) from exc
    raise noticed(AudioError, notices.WAV_NO_DATA(file=str(wav)))


def wav_duration_ms(wav: Path) -> int:
    """Length of a 16 kHz mono 16-bit wav. Raises AudioError for any other or a cut-short file."""
    frames, promised = _wav_layout(wav)
    actual = wav.stat().st_size
    if actual < promised:
        short = notices.WAV_CUT_SHORT(file=str(wav), actual=str(actual), promised=str(promised))
        raise noticed(AudioError, short)
    return frames * 1000 // SAMPLE_RATE


def _cached_duration_ms(wav: Path, stamp: dict[str, int]) -> int | None:
    try:
        if json.loads(read_text_file(_stamp_path(wav))) != stamp:
            return None
        frames, promised = _wav_layout(wav)
        return frames * 1000 // SAMPLE_RATE if wav.stat().st_size == promised else None
    except (OSError, ValueError, AudioError):
        return None


def _stderr_tail(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stderr.strip()[-_STDERR_TAIL_CHARS:]


def _require_audio_stream(video: Path, ffprobe: Path, cancel: threading.Event | None) -> None:
    proc = _run(
        [
            str(ffprobe),
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "csv=p=0",
            str(video.absolute()),
        ],
        f"ffprobe on {video.name}",
        shown=("ffprobe", video.name),
        timeout_s=_PROBE_TIMEOUT_S,
        cancel=cancel,
    )
    if proc.returncode != 0:
        failed = notices.PROBE_FAILED(video=video.name, detail=_stderr_tail(proc))
        raise noticed(AudioError, failed)
    if not proc.stdout.strip():
        raise noticed(NoAudioStreamError, notices.NO_AUDIO_TRACK(video=video.name))


def _ffmpeg_failure(video: Path, proc: subprocess.CompletedProcess[str]) -> AudioError:
    detail, status = _stderr_tail(proc), str(proc.returncode)
    stopped = (
        notices.FFMPEG_STOPPED(video=video.name, status=status, detail=detail)
        if detail
        else notices.FFMPEG_STOPPED_SILENTLY(video=video.name, status=status)
    )
    return noticed(AudioError, stopped)


def _flush_to_disk(path: Path) -> None:
    with path.open("rb+") as handle:
        os.fsync(handle.fileno())


def partial_name(wav_name: str) -> str:
    """The file `extract` builds `wav_name` in, which it writes over and removes."""
    return f".{wav_name}.partial"


def extract(
    video: Path,
    wav: Path,
    *,
    tool_dir: Path | None = None,
    timeout_s: float | None = DEFAULT_EXTRACT_TIMEOUT_S,
    cancel: threading.Event | None = None,
) -> ExtractResult:
    """Write `video`'s first audio track to `wav` as 16 kHz mono 16-bit PCM.

    A sidecar `<wav>.src.json` records the video's size and mtime as they were before
    ffmpeg started. The call returns early when the wav is intact and the stamp still
    matches. The wav appears only when complete. ffmpeg is killed and the partial file
    removed when `timeout_s` passes (AudioError) or `cancel` is set (ExtractCancelled).
    """
    if not video.is_file():
        raise noticed(FileNotFoundError, notices.VIDEO_NOT_FOUND(video=str(video)))
    stamp = _source_stamp(video)
    cached = _cached_duration_ms(wav, stamp)
    if cached is not None:
        log.info("skip extract: %s is up to date for %s", wav.name, video.name)
        return ExtractResult(wav, cached, skipped=True)

    ffmpeg = find_tool("ffmpeg", tool_dir)
    ffprobe = find_tool("ffprobe", tool_dir)
    _require_audio_stream(video, ffprobe, cancel)
    wav.parent.mkdir(parents=True, exist_ok=True)
    partial = wav.with_name(partial_name(wav.name))
    started = time.perf_counter()
    try:
        proc = _run(
            [
                str(ffmpeg),
                "-y",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(video.absolute()),
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(SAMPLE_RATE),
                "-c:a",
                "pcm_s16le",
                "-f",
                "wav",
                str(partial.absolute()),
            ],
            f"ffmpeg on {video.name}",
            shown=("ffmpeg", video.name),
            timeout_s=timeout_s,
            cancel=cancel,
        )
        if proc.returncode != 0:
            raise _ffmpeg_failure(video, proc)
        duration_ms = wav_duration_ms(partial)
        _flush_to_disk(partial)
        os.replace(partial, wav)
    finally:
        partial.unlink(missing_ok=True)
    write_text_file(_stamp_path(wav), json.dumps(stamp))
    log.info("extracted %s in %.1fs", wav.name, time.perf_counter() - started)
    return ExtractResult(wav, duration_ms, skipped=False)


def probe_duration_s(video: Path, tool_dir: Path | None = None) -> float | None:
    """The length of the media in seconds, or None when ffprobe is missing or cannot read it."""
    try:
        ffprobe = find_tool("ffprobe", tool_dir)
        proc = _run(
            [
                str(ffprobe),
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(video.absolute()),
            ],
            f"ffprobe on {video.name}",
            timeout_s=_PROBE_TIMEOUT_S,
        )
        return float(proc.stdout.strip()) if proc.returncode == 0 else None
    except (AudioError, ValueError):
        return None


def cut_clips(
    video: Path,
    starts_s: Sequence[float],
    length_s: float,
    out_dir: Path,
    *,
    tool_dir: Path | None = None,
) -> list[Path]:
    """Cut `length_s` seconds of the first audio track at each start as 16 kHz mono wav files in
    `out_dir`, a few at a time. A seek before the input reads only the pieces asked for, so the
    time does not grow with the length of the video."""
    ffmpeg = find_tool("ffmpeg", tool_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    def cut(index: int) -> Path:
        target = out_dir / f"clip{index:03d}.wav"
        proc = _run(
            [
                str(ffmpeg),
                "-y",
                "-nostdin",
                "-v",
                "error",
                "-ss",
                f"{starts_s[index]:.2f}",
                "-t",
                f"{length_s:g}",
                "-i",
                str(video.absolute()),
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(SAMPLE_RATE),
                "-c:a",
                "pcm_s16le",
                str(target),
            ],
            f"ffmpeg clip {index} of {video.name}",
            timeout_s=_CLIP_TIMEOUT_S,
        )
        if proc.returncode != 0:
            raise _ffmpeg_failure(video, proc)
        return target

    with ThreadPoolExecutor(_CLIP_WORKERS) as pool:
        return list(pool.map(cut, range(len(starts_s))))
