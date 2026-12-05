"""The sentences of Chinese as a video language, raised the way the app raises them.

`app/src/i18n/notices.z2.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_z2.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from notice_scenarios_f1 import Entry, _raised  # pyright: ignore[reportPrivateUsage]
from test_pipeline import Fakes
from test_source_lock import translated_chinese

from backend.core.pipeline import Settings, run


def collect(tmp: Path) -> dict[str, Entry]:
    video, folder, settings = translated_chinese(tmp)
    asked: dict[str, Settings] = {
        "job.sourceLocked": replace(settings, source_lang="en", target_lang="zh-TW", cues=None),
        "job.scriptLocked": replace(settings, keep_script=True),
    }

    def refusal(wanted: Settings) -> Entry:
        return _raised(lambda: run(video, folder, wanted, Fakes().ports()), tmp)

    return {name: refusal(wanted) for name, wanted in asked.items()}
