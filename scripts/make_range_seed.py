# pyright: basic, reportMissingImports=false
"""Build finished projects for the range-burn window check (`app/e2e/range-burn.mjs`).

    uv run python scripts/make_range_seed.py OUT

It makes two invented videos with ffmpeg and runs the pipeline over each with the fake engines the
API tests use, so no model runs, then writes the subtitle lines itself:

- `OUT/range-talk.mp4`, 4 minutes of a moving test picture with a silent sound track and a line
  every 6 s (`Line 7` and `第 7 句`), for the export and the subtitle checks.
- `OUT/range-long.mp4`, 2 hours at a small size with 3000 lines, for the timeline frame times.
- `OUT/range-portrait.mp4`, 30 seconds of a portrait picture with a line every 6 s, for the
  shape of the preview.

`OUT/projects/<id>` are the project folders to copy into the window's projects folder.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_api import GUARD, Rig, open_client  # noqa: E402

from backend.core.model import Cue  # noqa: E402
from backend.core.subtitle_io import render_subs, write_text_file  # noqa: E402
from backend.main import AppConfig, create_app  # noqa: E402


def make_video(path: Path, seconds: int, size: str, rate: int) -> None:
    subprocess.run(
        [
            *("ffmpeg", "-y", "-loglevel", "error"),
            *("-f", "lavfi", "-i", f"testsrc=s={size}:r={rate}:d={seconds}"),
            *("-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={seconds}"),
            *("-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"),
            *("-c:a", "aac", "-shortest", str(path)),
        ],
        check=True,
    )


def lines(count: int, every_ms: int, speak_ms: int) -> list[Cue]:
    return [
        Cue(n, n * every_ms + 500, n * every_ms + 500 + speak_ms, f"Line {n + 1}", f"第 {n + 1} 句")
        for n in range(count)
    ]


def finish(client: Any, video: Path, cues: list[Cue], projects: Path) -> Path:
    pid = client.post("/api/projects", json={"video_path": str(video)}).json()["id"]
    job = client.post(f"/api/projects/{pid}/jobs", json={}).json()
    deadline = time.monotonic() + 120
    while client.get(f"/api/jobs/{job['id']}").json()["status"] in ("queued", "running"):
        assert time.monotonic() < deadline, "the fake run did not end"
        time.sleep(0.1)
    folder = projects / pid
    for subs in folder.glob("subs*.json"):
        write_text_file(subs, render_subs(cues))
    return folder


def main() -> None:
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    talk, long = out / "range-talk.mp4", out / "range-long.mp4"
    make_video(talk, 240, "640x360", 25)
    make_video(long, 7200, "192x108", 5)
    portrait = out / "range-portrait.mp4"
    make_video(portrait, 30, "360x640", 25)
    data = out / "data"
    shutil.rmtree(data, ignore_errors=True)
    projects = out / "projects"
    shutil.rmtree(projects, ignore_errors=True)
    app = create_app(AppConfig(data, GUARD, Rig().resolve, projects_dir=projects))
    with open_client(app) as client:
        for video, cues in (
            (talk, lines(40, 6000, 4000)),
            (long, lines(3000, 2400, 1800)),
            (portrait, lines(5, 6000, 4000)),
        ):
            print(f"project folder {finish(client, video, cues, projects)}")


if __name__ == "__main__":
    main()
