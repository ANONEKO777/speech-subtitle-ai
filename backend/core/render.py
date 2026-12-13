"""Pictures and video made from a project's media with ffmpeg: a thumbnail, a still with the
subtitle burned in, and a clip or whole video with it burned in.

The subtitle goes in through libass from a temporary `.ass` file that ffmpeg reads from its own
working folder, so no Windows path ever sits inside the filter string. The input is seeked before
it is read, which restarts ffmpeg's clock at zero, so the cues are shifted by the start time (and
the person's subtitle offset) before the file is written.
"""

from __future__ import annotations

import functools
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from backend.core import process_guard
from backend.core.audio import AudioError, find_tool
from backend.core.bundle import is_bundled_ffmpeg
from backend.core.languages import Wrap
from backend.core.line_breaks import to_screens
from backend.core.model import Cue
from backend.core.notices import (
    NO_H264_LINUX,
    NO_H264_MAC_BUNDLED,
    NO_H264_MACOS,
    NO_H264_WINDOWS,
    PLAYER_BURN_BUSY,
    PLAYER_BURN_FAILED,
    PLAYER_PAST_END,
    PLAYER_RANGE_ORDER,
    PLAYER_RANGE_PAST_END,
    PLAYER_RANGE_SHORT,
    PLAYER_STILL_FAILED,
    PLAYER_STILL_NO_PICTURE,
    PLAYER_THUMBNAIL_FAILED,
    Notice,
    Template,
    noticed,
    notices_of,
)
from backend.core.playback import shift_cues
from backend.core.subtitle_io import BurnMode, render_burn_ass, write_text_file
from backend.core.target_routes import Screen

log = logging.getLogger(__name__)

CRF = 20
PRESET = "veryfast"
THUMB_WIDTH = 320
MIN_FPS = 5.0
MAX_FPS = 240.0
_MP4_AUDIO = frozenset({"aac", "mp3", "ac3", "eac3", "alac"})
_FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
_MF_QUALITY = "75"
_VT_QUALITY = "65"
"""VideoToolbox `-q:v` (0 to 100). A first guess, not a measured value (P37d)."""
_OPENH264 = ("-c:v", "libopenh264", "-rc_mode", "quality", "-b:v", "8M")
"""OpenH264, the H.264 encoder of the LGPL ffmpeg in the Linux app. 8 Mbit/s is a first guess for
the talks this app handles, not a measured value."""


_PROBE_TIMEOUT_S = 20


class EncoderMissing(AudioError):
    """Burn-in cannot run because this PC has no usable H.264 encoder."""


def _h264_mf_works(ffmpeg: str) -> bool:
    """Encodes one frame to the null device. `-encoders` lists h264_mf even where Windows has no
    H.264 encoder, so only an encode shows whether it is there."""
    return _one_frame_encodes(
        ffmpeg, ("-c:v", "h264_mf", "-rate_control", "quality", "-quality", _MF_QUALITY)
    )


def _one_frame_encodes(ffmpeg: str, codec_args: tuple[str, ...]) -> bool:
    if os.environ.get("VST_SIMULATE_NO_H264"):
        return False
    try:
        probe = subprocess.run(  # noqa: S603
            [
                ffmpeg,
                "-hide_banner",
                "-v",
                "error",
                "-nostdin",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=128x128:r=1",
                "-frames:v",
                "1",
                *codec_args,
                "-pix_fmt",
                "yuv420p",
                "-f",
                "null",
                os.devnull,
            ],  # fmt: skip
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=_PROBE_TIMEOUT_S,
            creationflags=_FLAGS,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    return probe.returncode == 0


@functools.cache
def _video_encoder(ffmpeg: str, system: str | None = None) -> tuple[str, ...]:
    """libx264 where this ffmpeg has it. The LGPL ffmpeg the installer ships has no x264 (it is
    GPL), so it uses the H.264 encoder that comes with Windows, tried once before the first burn.
    On a Mac it is VideoToolbox, and on Linux OpenH264, tried the same way. `system` is a
    `sys.platform` value.
    Raises EncoderMissing, which is not cached, so a fix on the PC works without a restart."""
    try:
        listed = subprocess.run(  # noqa: S603
            [ffmpeg, "-hide_banner", "-encoders"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=_PROBE_TIMEOUT_S,
            creationflags=_FLAGS,
        ).stdout
    except subprocess.TimeoutExpired:
        listed = ""
    if " libx264 " in listed:
        return ("-c:v", "libx264", "-preset", PRESET, "-crf", str(CRF))
    if (sys.platform if system is None else system) == "darwin":
        videotoolbox = ("-c:v", "h264_videotoolbox", "-q:v", _VT_QUALITY)
        if " h264_videotoolbox " in listed and _one_frame_encodes(ffmpeg, videotoolbox):
            return videotoolbox
        # Installing another ffmpeg cannot help the one inside the app, which is looked for first.
        said = NO_H264_MAC_BUNDLED() if is_bundled_ffmpeg(ffmpeg) else NO_H264_MACOS()
        raise noticed(EncoderMissing, said)
    if (sys.platform if system is None else system).startswith("linux"):
        if " libopenh264 " in listed and _one_frame_encodes(ffmpeg, _OPENH264):
            return _OPENH264
        raise noticed(EncoderMissing, NO_H264_LINUX())
    if not _h264_mf_works(ffmpeg):
        raise noticed(EncoderMissing, NO_H264_WINDOWS())
    return ("-c:v", "h264_mf", "-rate_control", "quality", "-quality", _MF_QUALITY)


MIN_PART_S = 1.0
"""The shortest part of a video a burn exports."""
_END_SLACK_S = 0.5
"""How far past the video's measured length a part may end and be cut back to it. The window's
player and ffprobe can disagree on the length by a few frames."""


class BadPart(ValueError):
    """The part of the video asked for cannot be burned."""


@dataclass(frozen=True, slots=True)
class Part:
    """The stretch of the video a burn covers, in seconds from the start of the video."""

    start_s: float
    end_s: float

    @property
    def duration_s(self) -> float:
        return self.end_s - self.start_s


def _clock(seconds: float) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3_600_000}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


def part_of(length_s: float, start_s: float, end_s: float | None) -> Part:
    """The part from `start_s` to `end_s` of a video `length_s` long (0 when unknown), or to its
    end when `end_s` is None. An end a little past the length is cut back to it. Raises BadPart
    for a part that starts at or after the end, ends before it starts, ends well past the video,
    or is shorter than `MIN_PART_S`."""
    if length_s and start_s >= length_s:
        raise noticed(BadPart, PLAYER_PAST_END())
    if end_s is None:
        if length_s <= start_s:
            raise noticed(BadPart, PLAYER_PAST_END())
        return Part(start_s, length_s)
    if end_s <= start_s:
        raise noticed(BadPart, PLAYER_RANGE_ORDER(start=_clock(start_s), end=_clock(end_s)))
    if length_s and end_s > length_s + _END_SLACK_S:
        said = PLAYER_RANGE_PAST_END(end=_clock(end_s), length=_clock(length_s))
        raise noticed(BadPart, said)
    part = Part(start_s, min(end_s, length_s) if length_s else end_s)
    if part.duration_s < MIN_PART_S:
        raise noticed(BadPart, PLAYER_RANGE_SHORT(min=f"{MIN_PART_S:g}"))
    return part


BurnState = Literal["running", "done", "failed", "cancelled"]


@dataclass(frozen=True, slots=True)
class SubtitleLook:
    """How burned subtitles look. `size_ratio` is the font height over the picture height."""

    mode: BurnMode
    zh_first: bool
    size_ratio: float
    color: str
    source_font: str = "Arial"
    target_font: str = "Microsoft JhengHei"
    screen: Screen | None = None
    """How the translation is cut into screens, for the routes that cut it."""


def _ass_file(
    folder: Path, cues: Sequence[Cue], wrap: Wrap, look: SubtitleLook, shift_ms: int
) -> None:
    if look.mode != "en":
        cues = to_screens(cues, wrap, look.screen)
    text = render_burn_ass(
        shift_cues(cues, shift_ms),
        wrap,
        mode=look.mode,
        zh_first=look.zh_first,
        size_ratio=look.size_ratio,
        color=look.color,
        source_font=look.source_font,
        target_font=look.target_font,
        screen=look.screen,
    )
    write_text_file(folder / "sub.ass", text)


def _run(command: list[str], cwd: Path | None, failed: Template, video: Path) -> None:
    proc = subprocess.run(  # noqa: S603
        command,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_FLAGS,
        timeout=120,
        check=False,
    )
    if proc.returncode != 0:
        said = failed(video=video.name, output=proc.stderr.strip()[-400:])
        raise noticed(AudioError, said)


_ONE_PICTURE = ("-update", "1")
"""Without it the image writer reads `%d` anywhere in the output path as a frame counter."""


def _partial(out: Path, kind: str, key: str) -> Path:
    """Where `out` is written before it gets its name. Short whatever `out` is called, so that it
    fits wherever `out` does."""
    return out.with_name(f".vst-{key}.{kind}")


def thumbnail(video: Path, at_s: float, out: Path) -> None:
    """A JPEG about `THUMB_WIDTH` wide of the frame at `at_s`."""
    partial = _partial(out, "tmp.jpg", uuid.uuid4().hex[:12])
    try:
        _run(
            [
                str(find_tool("ffmpeg")),
                "-y",
                "-nostdin",
                "-v",
                "error",
                "-ss",
                f"{at_s:.3f}",
                "-i",
                str(video.absolute()),
                "-frames:v",
                "1",
                "-vf",
                f"scale={THUMB_WIDTH}:-2",
                "-q:v",
                "4",
                *_ONE_PICTURE,
                str(partial),
            ],
            None,
            PLAYER_THUMBNAIL_FAILED,
            video,
        )
        os.replace(partial, out)
    finally:
        partial.unlink(missing_ok=True)


_LOOK_BACK_S = (1.0, 15.0)
"""How far before a time with no frame at or after it the last frame is looked for. The picture can
stop well before the sound does, so a second, longer look follows the short one."""


def still(
    video: Path,
    at_s: float,
    out: Path,
    *,
    burn: tuple[Sequence[Cue], Wrap, SubtitleLook, int] | None,
) -> None:
    """The frame at `at_s` as a PNG at the video's own size, or the last frame when the picture has
    ended by then. `burn` is the cues, their wrap, the look and the person's subtitle offset, when
    the subtitle goes into the picture."""
    with tempfile.TemporaryDirectory(prefix="vst-still-") as tmp:
        folder = Path(tmp)
        partial = _partial(out, "tmp.png", uuid.uuid4().hex[:12])

        def grab(from_s: float, frames: Sequence[str]) -> None:
            command = [str(find_tool("ffmpeg")), "-y", "-nostdin", "-v", "error"]
            command += ["-ss", f"{from_s:.3f}", "-i", str(video.absolute()), *frames]
            if burn is not None:
                cues, wrap, look, offset_ms = burn
                _ass_file(folder, cues, wrap, look, offset_ms - round(from_s * 1000))
                command += ["-vf", "ass=sub.ass"]
            _run([*command, *_ONE_PICTURE, str(partial)], folder, PLAYER_STILL_FAILED, video)

        try:
            grab(at_s, ("-frames:v", "1"))
            for back in _LOOK_BACK_S:
                if partial.exists():
                    break
                # Every frame is written over the one before it, so the last one stays.
                grab(max(0.0, at_s - back), ())
            if not partial.exists():
                raise noticed(AudioError, PLAYER_STILL_NO_PICTURE(video=video.name))
            os.replace(partial, out)
        finally:
            partial.unlink(missing_ok=True)


def _audio_codec(video: Path) -> str:
    try:
        proc = subprocess.run(  # noqa: S603
            [
                str(find_tool("ffprobe")),
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=codec_name",
                "-of",
                "csv=p=0",
                str(video.absolute()),
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_FLAGS,
            timeout=30,
            check=False,
        )
    except (AudioError, subprocess.TimeoutExpired):
        return ""
    return proc.stdout.strip()


def parse_rate(text: str) -> float | None:
    """A frame rate ffprobe prints as `30000/1001`, or None when it is `0/0` or not a number."""
    num, _, den = text.strip().partition("/")
    try:
        value = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return None
    return value if MIN_FPS <= value <= MAX_FPS else None


def frame_rate(video: Path) -> float | None:
    """The frames per second one step of the player should move by: the stream's base rate
    (`r_frame_rate`, the tick every timestamp is a multiple of, so a variable-rate stream steps by
    its shortest frame), else its average. None when ffprobe cannot tell."""
    try:
        proc = subprocess.run(  # noqa: S603
            [
                str(find_tool("ffprobe")),
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=r_frame_rate,avg_frame_rate",
                "-of",
                "csv=p=0",
                str(video.absolute()),
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_FLAGS,
            timeout=30,
            check=False,
        )
    except (AudioError, subprocess.TimeoutExpired):
        return None
    for field_ in proc.stdout.strip().split(","):
        if (rate := parse_rate(field_)) is not None:
            return rate
    return None


@dataclass(slots=True)
class BurnJob:
    id: str
    output: Path
    state: BurnState = "running"
    project_id: str = ""
    percent: float = 0.0
    error: str | None = None
    error_notices: tuple[Notice, ...] = ()
    started: float = 0.0
    finished: float | None = None
    cancel: threading.Event = field(default_factory=threading.Event)


_HALF_BURN = re.compile(r"\.vst-[0-9a-f]{12}\.part\.mp4")
"""The name `_partial` gives a burn that is being written."""


def _clear_half_burns(notes: Path) -> None:
    """Remove what the burns of an earlier run left half written. Closing the app ends the service
    and its ffmpeg at once, with no chance to tidy up. A note whose file cannot be removed now, on a
    drive that is away, is kept for the next start."""
    for note in notes.glob("*"):
        try:
            half = Path(note.read_text(encoding="utf-8"))
            if _HALF_BURN.fullmatch(half.name):
                half.unlink(missing_ok=True)
            note.unlink()
        except UnicodeDecodeError:
            note.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("could not clear a half written burn noted in %s: %s", note, exc)


class BurnBook:
    """The burn-in exports of this run of the service, one at a time. A job's ffmpeg is a child
    of the service, so shutting down cancels it. With a `notes` folder, each file being written is
    noted there, and a new book removes those an earlier run never finished."""

    def __init__(self, notes: Path | None = None) -> None:
        self._notes = notes
        if notes is not None:
            _clear_half_burns(notes)
        self._lock = threading.Lock()
        self._jobs: dict[str, BurnJob] = {}
        self._threads: list[threading.Thread] = []

    def get(self, job_id: str) -> BurnJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def running(self) -> BurnJob | None:
        with self._lock:
            return next((j for j in self._jobs.values() if j.state == "running"), None)

    def start(
        self,
        video: Path,
        out: Path,
        *,
        cues: Sequence[Cue],
        wrap: Wrap,
        look: SubtitleLook,
        offset_ms: int,
        part: Part,
        on_done: Callable[[BurnJob], None] | None = None,
        project_id: str = "",
        admit: Callable[[], object] | None = None,
    ) -> BurnJob:
        """Begin burning `part` of the video into `out`. Refuses while another burn
        runs. The caller has chosen a free `out` name. `admit` runs with the book held, so it and
        `holding` never overlap, and raises when the project may no longer be burned."""
        with self._lock:
            if any(j.state == "running" for j in self._jobs.values()):
                raise noticed(BurnBusy, PLAYER_BURN_BUSY())
            if admit is not None:
                admit()
            job = BurnJob(
                uuid.uuid4().hex[:12], out, project_id=project_id, started=time.monotonic()
            )
            self._jobs[job.id] = job
            for old in [j for j in self._jobs.values() if j.state != "running"][:-20]:
                del self._jobs[old.id]
            thread = threading.Thread(
                target=self._run,
                args=(job, video, cues, wrap, look, offset_ms, part, on_done),
                daemon=True,
            )
            self._threads.append(thread)
        thread.start()
        return job

    @contextmanager
    def holding(self, project_id: str) -> Generator[bool]:
        """Hold off new burns while the caller works on the project's files. Yields whether a
        burn of that project is running."""
        with self._lock:
            yield any(
                j.state == "running" and j.project_id == project_id for j in self._jobs.values()
            )

    def cancel(self, job_id: str) -> bool:
        job = self.get(job_id)
        if job is None:
            return False
        job.cancel.set()
        return True

    def shutdown(self) -> None:
        with self._lock:
            jobs, threads = list(self._jobs.values()), list(self._threads)
        for job in jobs:
            job.cancel.set()
        for thread in threads:
            thread.join(timeout=10)

    def _finish(
        self,
        job: BurnJob,
        state: BurnState,
        error: str | None = None,
        notices: tuple[Notice, ...] = (),
    ) -> None:
        with self._lock:
            job.state, job.error, job.finished = state, error, time.monotonic()
            job.error_notices = notices
            if state == "done":
                job.percent = 100.0

    def _run(
        self,
        job: BurnJob,
        video: Path,
        cues: Sequence[Cue],
        wrap: Wrap,
        look: SubtitleLook,
        offset_ms: int,
        part: Part,
        on_done: Callable[[BurnJob], None] | None,
    ) -> None:
        partial = _partial(job.output, "part.mp4", job.id)
        note = None if self._notes is None else self._notes / job.id
        try:
            if note is not None:
                note.parent.mkdir(parents=True, exist_ok=True)
                write_text_file(note, str(partial.absolute()))
            with tempfile.TemporaryDirectory(prefix="vst-burn-") as tmp:
                folder = Path(tmp)
                _ass_file(folder, cues, wrap, look, offset_ms - round(part.start_s * 1000))
                self._encode(job, video, folder, partial, part)
            if job.cancel.is_set():
                self._finish(job, "cancelled")
                return
            os.replace(partial, job.output)
            self._finish(job, "done")
            if on_done:
                on_done(job)
        except Exception as exc:  # noqa: BLE001
            self._finish(job, "failed", str(exc), notices_of(exc))
        finally:
            partial.unlink(missing_ok=True)
            if note is not None:
                note.unlink(missing_ok=True)

    def _encode(
        self,
        job: BurnJob,
        video: Path,
        folder: Path,
        partial: Path,
        part: Part,
    ) -> None:
        audio = (
            ["-c:a", "copy"]
            if _audio_codec(video) in _MP4_AUDIO
            else ["-c:a", "aac", "-b:a", "192k"]
        )
        ffmpeg = str(find_tool("ffmpeg"))
        command = [
            ffmpeg,
            "-y",
            "-nostdin",
            "-v",
            "error",
            "-progress",
            "pipe:1",
            "-nostats",
            "-ss",
            f"{part.start_s:.3f}",
            "-i",
            str(video.absolute()),
            "-t",
            f"{part.duration_s:.3f}",
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-vf",
            "ass=sub.ass",
            *_video_encoder(ffmpeg),
            "-pix_fmt",
            "yuv420p",
            *audio,
            "-movflags",
            "+faststart",
            str(partial.absolute()),
        ]
        with (
            tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as errors,
            subprocess.Popen(  # noqa: S603
                command,
                cwd=folder,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=errors,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=_FLAGS,
            ) as proc,
        ):
            process_guard.adopt(proc)
            stop = threading.Thread(target=self._kill_on_cancel, args=(job, proc), daemon=True)
            stop.start()
            assert proc.stdout is not None
            for line in proc.stdout:
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and value.isdigit():
                    job.percent = min(99.0, int(value) / 1e6 / part.duration_s * 100)
            code = proc.wait()
            if job.cancel.is_set():
                return
            if code != 0:
                errors.seek(0)
                said = PLAYER_BURN_FAILED(output=errors.read().strip()[-400:])
                raise noticed(AudioError, said)

    @staticmethod
    def _kill_on_cancel(job: BurnJob, proc: subprocess.Popen[str]) -> None:
        while proc.poll() is None:
            if job.cancel.wait(0.2):
                proc.kill()
                return


class BurnBusy(Exception):
    """A burn-in export is already running."""
