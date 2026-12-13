"""Videos whose names ffmpeg reads as a pattern, or that leave no room for what is added to them:
screenshots, burned clips and thumbnails are saved under them, and nothing else is left behind."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from test_api import GUARD, Rig, open_client

from backend.core import render
from backend.main import AppConfig, create_app

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")

WINDOWS = sys.platform == "win32"
LONG = "L" * 221 if WINDOWS else "講" * 83
"""About as long as a video's name can be: 255 characters on Windows, 255 bytes elsewhere."""


def as_counted(name: str) -> int:
    """The length of a file name the way its file system counts it."""
    return len(name.encode("utf-16-le")) // 2 if WINDOWS else len(name.encode("utf-8"))


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("media") / "seed.mp4"
    subprocess.run(  # noqa: S603
        [  # noqa: S607
            *("ffmpeg", "-v", "error", "-y"),
            *("-f", "lavfi", "-i", "color=c=0x203040:s=320x180:d=3:r=25"),
            *("-f", "lavfi", "-i", "sine=frequency=440:duration=3"),
            *("-c:v", "mpeg4", "-c:a", "aac", "-shortest", str(path)),
        ],
        check=True,
    )
    return path


def put(clip: Path, video: Path) -> Path:
    video.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(clip, f"\\\\?\\{video}" if WINDOWS else video)
    if not os.path.isfile(video):
        pytest.skip("this system does not open a path this long")
    return video


def until(done: Any) -> dict[str, Any]:
    deadline = time.monotonic() + 60
    while (state := done()) is None:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    return state


def finished(client: Any, url: str, key: str, running: tuple[str, ...]) -> dict[str, Any]:
    def look() -> dict[str, Any] | None:
        body = client.get(url).json()
        return None if body[key] in running else body

    return until(look)


@pytest.mark.parametrize(
    "stem",
    ["episode %d", "clip%03d", "My%20demo", LONG],
    ids=["percent-d", "percent-03d", "url-name", "long"],
)
def test_screenshots_and_a_burned_clip_are_saved_for_an_awkward_video_name(
    tmp_path: Path, clip: Path, stem: str
) -> None:
    video = put(clip, tmp_path / "v" / f"{stem}.mp4")
    data = tmp_path / "data %03d"  # the folder the pictures go to can read as a pattern too
    with open_client(create_app(AppConfig(data, GUARD, Rig().resolve))) as client:
        pid = client.post("/api/projects", json={"video_path": str(video)}).json()["id"]
        job = client.post(f"/api/projects/{pid}/jobs", json={}).json()
        ran = finished(client, f"/api/jobs/{job['id']}", "status", ("queued", "running"))
        assert ran["status"] == "done", ran

        shots = [
            client.post(f"/api/projects/{pid}/screenshot", json=body)
            for body in ({"time_s": 0.5}, {"time_s": 0.5}, {"time_s": 1.0, "burn": True})
        ]
        assert [r.status_code for r in shots] == [200, 200, 200], [r.text[:300] for r in shots]
        burn = client.post(f"/api/projects/{pid}/burn", json={"end_s": 1})
        assert burn.status_code == 202, burn.text
        burned = finished(client, f"/api/burns/{burn.json()['id']}", "state", ("running",))
        assert burned["state"] == "done", burned["error"]
        assert client.get(f"/api/projects/{pid}/thumbnail").status_code == 200

    pictures = [Path(r.json()["path"]) for r in shots]
    export = Path(burned["output"])
    assert sorted((data / "screenshots").iterdir()) == sorted(pictures)
    assert list((data / "exports").iterdir()) == [export]
    ends = ["_00-00-00.500.png", "_00-00-00.500-2.png", "_00-00-01.000_sub.png"]
    for path, end in zip(
        [*pictures, export], [*ends, ".00-00-00.000_00-00-01.000.zh-TW.burned.mp4"], strict=True
    ):
        assert path.is_file()
        assert path.name.startswith(stem[:12]) and path.name.endswith(end), path.name
        assert as_counted(path.name) <= 255
        if WINDOWS:
            assert len(str(path)) <= 259, "a Windows without long paths cannot open it"
    assert sorted(video.parent.iterdir()) == [video]


def test_a_name_that_fits_is_not_shortened(tmp_path: Path, clip: Path) -> None:
    video = put(clip, tmp_path / "v" / "a talk of an ordinary length.mp4")
    data = tmp_path / "data"
    with open_client(create_app(AppConfig(data, GUARD, Rig().resolve))) as client:
        pid = client.post("/api/projects", json={"video_path": str(video)}).json()["id"]
        shot = client.post(f"/api/projects/{pid}/screenshot", json={"time_s": 0.5}).json()

    assert Path(shot["path"]).name == "a talk of an ordinary length_00-00-00.500.png"


def test_a_thumbnail_is_written_into_a_folder_that_reads_as_a_pattern(
    tmp_path: Path, clip: Path
) -> None:
    out = tmp_path / "episode %d" / "thumbnail.jpg"
    out.parent.mkdir()

    render.thumbnail(clip, 0.5, out)

    assert list(out.parent.iterdir()) == [out]
    assert list(tmp_path.iterdir()) == [out.parent]
