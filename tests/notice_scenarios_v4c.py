"""The sentences of burning a chosen part of a video, with their notices.

`app/src/i18n/notices.v4c.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_v4c.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows.
"""

from __future__ import annotations

from pathlib import Path

from notice_scenarios_f1 import Entry, _raised  # pyright: ignore[reportPrivateUsage]

from backend.core.render import part_of


def collect(tmp: Path) -> dict[str, Entry]:
    return {
        "player.rangeOrder": _raised(lambda: part_of(600.0, 90.0, 75.5), tmp),
        "player.rangePastEnd": _raised(lambda: part_of(600.0, 90.0, 3725.25), tmp),
        "player.rangeShort": _raised(lambda: part_of(600.0, 90.0, 90.5), tmp),
    }
