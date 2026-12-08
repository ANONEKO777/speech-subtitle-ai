"""The sentences of the speech pin, raised the way the app raises them.

`app/src/i18n/notices.rr1.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_rr1.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from notice_scenarios_f1 import Entry, _raised  # pyright: ignore[reportPrivateUsage]
from test_pipeline import SETTINGS, Fakes

from backend.core.model import Project
from backend.core.pipeline import run
from backend.core.subtitle_io import render_project, write_text_file


def collect(tmp: Path) -> dict[str, Entry]:
    video, folder = tmp / "talk.mp4", tmp / "p"
    video.write_bytes(b"video")
    run(video, folder, SETTINGS, Fakes().ports())

    spoken = folder / "subs.en.json"
    kept = spoken.read_bytes()
    spoken.unlink()
    korean = replace(SETTINGS, target_lang="ko")
    missing = _raised(lambda: run(video, folder, korean, Fakes().ports()), tmp)

    spoken.write_bytes(kept)
    (folder / "project.json").rename(folder / "project.json.damaged-20261201-000000")
    write_text_file(folder / "project.json", render_project(Project(str(video))))
    lost = _raised(lambda: run(video, folder, SETTINGS, Fakes().ports()), tmp)

    return {"run.sourceSubsMissing": missing, "project.recordLost": lost}
