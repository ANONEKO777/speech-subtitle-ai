"""The sentences of recognising one part of a video again, with their notices.

`app/src/i18n/notices.redo.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_redo.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows.
"""

from __future__ import annotations

from pathlib import Path

from notice_scenarios_f1 import Entry, _raised  # pyright: ignore[reportPrivateUsage]

from backend.core import notices, redo_range
from backend.core.notices import noticed


def collect(tmp: Path) -> dict[str, Entry]:
    def no_speech() -> None:
        raise noticed(ValueError, notices.REDO_NO_SPEECH())

    def nothing_to_undo() -> None:
        raise noticed(ValueError, notices.REDO_NO_UNDO())

    return {
        "redo.noSpeech": _raised(no_speech, tmp),
        "redo.rangeBad": _raised(lambda: redo_range.check_range(754_000, 723_000, None), tmp),
        "redo.rangeShort": _raised(lambda: redo_range.part_of([], 6000, 6400), tmp),
        "redo.noUndo": _raised(nothing_to_undo, tmp),
    }
