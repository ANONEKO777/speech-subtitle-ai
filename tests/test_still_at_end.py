"""A screenshot asked for at the very end of a video, where no frame starts."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from backend.core import render
from backend.core.audio import AudioError
from backend.core.languages import get
from backend.core.model import Cue
from backend.core.notices import notices_of

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")

LAST_FRAME_S = 2.96
"""Where the last of the 75 frames of a three second clip at 25 a second starts."""


def clip(path: Path, picture_s: int, sound_s: int) -> Path:
    subprocess.run(  # noqa: S603
        [  # noqa: S607
            *("ffmpeg", "-v", "error", "-y"),
            *("-f", "lavfi", "-i", f"testsrc=s=320x180:d={picture_s}:r=25"),
            *("-f", "lavfi", "-i", f"sine=d={sound_s}"),
            *("-c:v", "mpeg4", "-c:a", "aac", str(path)),
        ],
        check=True,
    )
    return path


def picture(video: Path, at_s: float, out: Path, cues: list[Cue] | None = None) -> bytes:
    look = render.SubtitleLook("both", True, 0.08, "#FFFFFF")
    burn = None if cues is None else (cues, get("zh-TW").wrap, look, 0)
    render.still(video, at_s, out, burn=burn)
    return out.read_bytes()


@pytest.mark.parametrize("past", [2.98, 3.0, 3.4])
def test_a_still_at_the_end_is_the_last_frame(tmp_path: Path, past: float) -> None:
    video = clip(tmp_path / "talk.mp4", 3, 3)

    last = picture(video, LAST_FRAME_S, tmp_path / "last.png")
    asked = picture(video, past, tmp_path / "asked.png")

    assert asked == last
    assert sorted(p.name for p in tmp_path.iterdir()) == ["asked.png", "last.png", "talk.mp4"]


def test_a_still_at_the_end_carries_the_subtitle_shown_there(tmp_path: Path) -> None:
    video = clip(tmp_path / "talk.mp4", 3, 3)
    cues = [Cue(0, 2000, 3000, "The last words", "最後一句")]

    plain = picture(video, 3.0, tmp_path / "plain.png")
    burned = picture(video, 3.0, tmp_path / "burned.png", cues)

    assert burned != plain


def test_a_still_after_the_picture_stopped_but_not_the_sound_is_its_last_frame(
    tmp_path: Path,
) -> None:
    video = clip(tmp_path / "talk.mp4", 3, 9)

    last = picture(video, LAST_FRAME_S, tmp_path / "last.png")

    assert picture(video, 8.5, tmp_path / "asked.png") == last


def test_a_time_far_from_any_picture_is_refused_in_words(tmp_path: Path) -> None:
    video = clip(tmp_path / "talk.mp4", 1, 40)

    with pytest.raises(AudioError) as refused:
        picture(video, 39.0, tmp_path / "asked.png")

    assert [n.code for n in notices_of(refused.value)] == ["player.stillNoPicture"]
    assert [p.name for p in tmp_path.iterdir()] == ["talk.mp4"]
