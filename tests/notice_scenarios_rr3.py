"""The sentences of running speech recognition again, with their notices.

`app/src/i18n/notices.rr3.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_rr3.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows.
"""

from __future__ import annotations

from pathlib import Path

from notice_scenarios_f1 import Entry, _raised  # pyright: ignore[reportPrivateUsage]

from backend.core import notices
from backend.core.notices import noticed
from backend.core.project_folders import Folders, commit


def collect(tmp: Path) -> dict[str, Entry]:
    folders = Folders(tmp / "0123456789abcdef")
    folders.staging.mkdir()
    folders.ready.mkdir()

    in_use = _raised(lambda: commit(folders), tmp)

    def too_little_space() -> None:
        raise noticed(ValueError, notices.RERUN_NO_SPACE(needed="120", free="49"))

    return {"rerun.filesInUse": in_use, "rerun.noSpace": _raised(too_little_space, tmp)}
