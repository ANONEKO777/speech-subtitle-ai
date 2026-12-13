"""Burning the subtitle into a chosen part of a video: the part is checked where the request comes
in, and the clip ffmpeg writes starts on the right frame, is as long as the part, keeps its sound
and shows the cue that was on screen at each moment of the source."""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Generator
from pathlib import Path

import pytest
from test_api import GUARD, Client, Rig, open_client
from test_player_api import pick, processed

from backend.core import notices, render
from backend.core.languages import get
from backend.core.model import Cue
from backend.core.render import BadPart, BurnBook, Part, SubtitleLook, part_of
from backend.main import AppConfig, create_app

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")

FPS = 25
LENGTH_S = 10
LOOK = SubtitleLook("both", True, 0.08, "#ffffff")
WRAP = get("zh-TW").wrap
CUES = [
    Cue(0, 500, 1500, "First line", "第一句"),
    Cue(1, 2500, 4000, "Crosses the start", "跨過開頭"),
    Cue(2, 5500, 7000, "Crosses the end", "跨過結尾"),
    Cue(3, 8500, 9800, "Last line", "最後一句"),
]


def test_a_part_inside_the_video_is_kept_as_asked() -> None:
    assert part_of(10.0, 0.0, 3.0) == Part(0.0, 3.0)
    assert part_of(10.0, 3.0, 6.0) == Part(3.0, 6.0)
    assert part_of(10.0, 7.0, 10.0) == Part(7.0, 10.0)
    assert part_of(10.0, 2.0, None) == Part(2.0, 10.0)
    assert part_of(0.0, 2.0, 5.0) == Part(2.0, 5.0), "a length nobody knows checks nothing"


def test_an_end_a_few_frames_past_the_length_is_cut_back_to_it() -> None:
    assert part_of(10.0, 9.0, 10.3) == Part(9.0, 10.0)


@pytest.mark.parametrize(
    ("start", "end", "said"),
    [
        (5.0, 5.0, notices.PLAYER_RANGE_ORDER(start="0:00:05.000", end="0:00:05.000")),
        (6.0, 4.5, notices.PLAYER_RANGE_ORDER(start="0:00:06.000", end="0:00:04.500")),
        (2.0, 2.5, notices.PLAYER_RANGE_SHORT(min="1")),
        (9.6, 10.2, notices.PLAYER_RANGE_SHORT(min="1")),
        (5.0, 12.0, notices.PLAYER_RANGE_PAST_END(end="0:00:12.000", length="0:00:10.000")),
        (10.0, 11.0, notices.PLAYER_PAST_END()),
        (12.0, None, notices.PLAYER_PAST_END()),
    ],
)
def test_a_part_that_cannot_be_burned_says_why(
    start: float, end: float | None, said: notices.Notice
) -> None:
    with pytest.raises(BadPart) as caught:
        part_of(10.0, start, end)
    assert notices.notices_of(caught.value) == (said,)


@pytest.fixture
def clip(tmp_path: Path) -> Path:
    """Ten seconds of a moving test picture with a silent sound track, so each frame differs from
    the next and the clip has sound to keep."""
    path = tmp_path / "talk.mp4"
    subprocess.run(
        [
            *("ffmpeg", "-v", "error", "-y"),
            *("-f", "lavfi", "-i", f"testsrc2=s=480x270:r={FPS}:d={LENGTH_S}"),
            *("-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={LENGTH_S}"),
            *("-c:v", "libx264", "-g", "50", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"),
            str(path),
        ],
        check=True,
    )
    return path


def _probe(path: Path, entries: str, stream: str) -> str:
    return subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", entries]
        + ["-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _frame(path: Path, at_s: float, band: str) -> bytes:
    """The grey pixels of one band of the frame at `at_s`: `top` holds the moving picture and
    `bottom` the subtitle."""
    crop = "crop=iw:ih/3:0:0" if band == "top" else "crop=iw:ih/3:0:ih*2/3"
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{at_s:.3f}", "-i", str(path), "-frames:v", "1"]
        + ["-vf", f"{crop},format=gray", "-f", "rawvideo", "-"],
        capture_output=True,
        check=True,
    ).stdout


def _apart(a: bytes, b: bytes) -> float:
    assert len(a) == len(b) > 0
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)


def _still(video: Path, at_s: float, out: Path, burned: bool, offset_ms: int = 0) -> Path:
    render.still(video, at_s, out, burn=(CUES, WRAP, LOOK, offset_ms) if burned else None)
    return out


def _burn(video: Path, out: Path, part: Part, offset_ms: int = 0) -> render.BurnJob:
    book = BurnBook()
    job = book.start(video, out, cues=CUES, wrap=WRAP, look=LOOK, offset_ms=offset_ms, part=part)
    deadline = time.monotonic() + 60
    while job.state == "running":
        assert time.monotonic() < deadline
        time.sleep(0.05)
    book.shutdown()
    assert job.state == "done", job.error
    return job


def _shows(out: Path, at_s: float, source: Path, source_s: float, tmp: Path, offset_ms: int = 0):
    """How far the subtitle band of `out` at `at_s` is from the source at `source_s` with its
    subtitle burned in, and from it without."""
    burned = _still(source, source_s, tmp / f"b{source_s}.png", True, offset_ms)
    plain = _still(source, source_s, tmp / f"p{source_s}.png", False)
    got = _frame(out, at_s, "bottom")
    return _apart(got, _frame(burned, 0, "bottom")), _apart(got, _frame(plain, 0, "bottom"))


@needs_ffmpeg
@pytest.mark.parametrize(
    "part", [Part(0.0, 3.0), Part(3.0, 6.0), Part(7.0, 10.0), Part(0.0, 10.0)], ids=str
)
def test_the_clip_is_as_long_as_the_part_starts_on_its_frame_and_keeps_the_sound(
    clip: Path, tmp_path: Path, part: Part
) -> None:
    out = tmp_path / "out.mp4"
    _burn(clip, out, part)

    length = float(_probe(out, "stream=duration", "v:0"))
    assert abs(length - part.duration_s) <= 1 / FPS, length
    assert _probe(out, "stream=codec_type", "a:0") == "audio"
    first = _frame(out, 0, "top")
    near = [part.start_s + step / FPS for step in (-1, 0, 1) if part.start_s + step / FPS >= 0]
    closest = min(near, key=lambda at: _apart(first, _frame(clip, at, "top")))
    assert closest == part.start_s, "the clip starts a frame early or late"


@needs_ffmpeg
def test_cues_that_cross_either_end_show_inside_the_clip_and_a_gap_stays_clear(
    clip: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out.mp4"
    _burn(clip, out, Part(3.0, 6.0))

    for at_s in (
        0.2,
        2.8,
    ):  # 3.2 s is inside the cue across the start, 5.8 s the one across the end
        to_burned, to_plain = _shows(out, at_s, clip, 3.0 + at_s, tmp_path)
        assert to_burned * 3 < to_plain, (at_s, to_burned, to_plain)
    to_burned, to_plain = _shows(out, 1.5, clip, 4.5, tmp_path)
    assert to_plain < 4, "4.5 s is between two cues"


@needs_ffmpeg
def test_the_subtitle_offset_moves_the_cues_inside_the_part(clip: Path, tmp_path: Path) -> None:
    out = tmp_path / "out.mp4"
    _burn(clip, out, Part(3.0, 6.0), offset_ms=1000)

    # 4.6 s on the video is 3.6 s of the cues, inside the cue across the start
    to_burned, to_plain = _shows(out, 1.6, clip, 4.6, tmp_path, offset_ms=1000)
    assert to_burned * 3 < to_plain, (to_burned, to_plain)


@pytest.fixture
def client(tmp_path: Path) -> Generator[Client]:
    app = create_app(AppConfig(tmp_path / "data", GUARD, Rig().resolve))
    with open_client(app) as c:
        yield c


@needs_ffmpeg
def test_the_route_names_the_file_after_the_part_and_refuses_a_bad_one(
    client: Client, clip: Path, tmp_path: Path
) -> None:
    pid, _ = processed(client, clip)
    folder = str(pick(tmp_path, tmp_path / "out"))

    for body in (
        {"start_s": 6, "end_s": 4},
        {"start_s": 4, "end_s": 4.5},
        {"start_s": 4, "end_s": 30},
        {"start_s": 4, "duration_s": 3},
    ):
        refused = client.post(f"/api/projects/{pid}/burn", json={"dir": folder, **body})
        assert refused.status_code == 422, body
    said = client.post(f"/api/projects/{pid}/burn", json={"start_s": 6, "end_s": 4}).json()
    assert said["notices"][0]["code"] == "player.rangeOrder", said

    start = client.post(
        f"/api/projects/{pid}/burn", json={"dir": folder, "start_s": 61.5 / 60, "end_s": 4.25}
    )
    assert start.status_code == 202, start.text
    job = start.json()
    while job["state"] == "running":
        time.sleep(0.05)
        job = client.get(f"/api/burns/{job['id']}").json()
    assert job["state"] == "done", job
    assert Path(job["output"]).name == "talk.00-00-01.025_00-00-04.250.zh-TW.burned.mp4"
    assert abs(float(_probe(Path(job["output"]), "stream=duration", "v:0")) - 3.225) <= 1 / FPS


@needs_ffmpeg
def test_a_part_cancelled_while_it_burns_leaves_no_file(
    client: Client, clip: Path, tmp_path: Path
) -> None:
    pid, _ = processed(client, clip)
    folder = pick(tmp_path, tmp_path / "out")
    job = client.post(
        f"/api/projects/{pid}/burn", json={"dir": str(folder), "start_s": 1, "end_s": 9}
    ).json()
    assert client.post(f"/api/burns/{job['id']}/cancel").json() == {"ok": True}
    while job["state"] == "running":
        time.sleep(0.05)
        job = client.get(f"/api/burns/{job['id']}").json()
    assert job["state"] == "cancelled"
    assert list(folder.iterdir()) == []


def _band_frames(path: Path) -> list[bytes]:
    """The bottom band of every frame of `path`, in order."""
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vf", "crop=iw:ih/3:0:ih*2/3,format=gray"]
        + ["-f", "rawvideo", "-"],
        capture_output=True,
        check=True,
    ).stdout
    size = 480 * 90
    assert len(out) % size == 0
    return [out[i : i + size] for i in range(0, len(out), size)]


def _flips(on: list[bool]) -> list[int]:
    """The frame numbers at which `on` changes, counting a first frame that is on."""
    return [i for i, now in enumerate(on) if now != (on[i - 1] if i else False)]


@needs_ffmpeg
@pytest.mark.parametrize("part", [Part(0.0, 3.0), Part(3.0, 6.0), Part(0.0, 10.0)], ids=str)
def test_a_cue_shows_on_the_frame_it_starts_and_goes_on_the_frame_it_ends(
    clip: Path, tmp_path: Path, part: Part
) -> None:
    """The subtitle is judged against the source clip frame by frame, so a shifted track (here
    anything over one frame) shows as a cue that appears or goes late or early."""
    out = tmp_path / "out.mp4"
    _burn(clip, out, part)
    plain = tmp_path / "plain.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", f"{part.start_s}", "-t", f"{part.duration_s}"]
        + ["-i", str(clip), "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(plain)],
        check=True,
    )
    burned, bare = _band_frames(out), _band_frames(plain)
    assert abs(len(burned) - len(bare)) <= 1
    seen = [_apart(a, b) > 3 for a, b in zip(burned, bare, strict=False)]
    due = [
        any(c.start_ms <= (part.start_s + i / FPS) * 1000 < c.end_ms for c in CUES)
        for i in range(len(seen))
    ]
    got, want = _flips(seen), _flips(due)
    assert len(got) == len(want), (got, want)
    assert all(abs(g - w) <= 1 for g, w in zip(got, want, strict=True)), (got, want)
