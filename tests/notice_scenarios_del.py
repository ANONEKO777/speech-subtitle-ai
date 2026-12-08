"""The sentences of deleting a video from the library, with their notices.

`app/src/i18n/notices.del.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_del.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from notice_scenarios_f1 import Entry, _raised  # pyright: ignore[reportPrivateUsage]

from backend.core import notices, project_folders
from backend.core.deletion import Refused
from backend.core.notices import Template, noticed


def _refusal(template: Template, tmp: Path) -> Entry:
    def refuse() -> None:
        raise noticed(Refused, template())

    return _raised(refuse, tmp)


def _held_file(tmp: Path) -> Entry:
    live = tmp / "0123456789abcdef"
    live.mkdir()
    (live / "audio.wav").write_bytes(b"x")
    project_folders.mark_deleted(live, None)

    def held(path: Path) -> None:
        raise PermissionError("another program has it open")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(project_folders, "_remove_file", held)
        return _raised(lambda: project_folders.finish_deletion(live, project_folders.Video()), tmp)


def collect(tmp: Path) -> dict[str, Entry]:
    return {
        "delete.jobActive": _refusal(notices.DELETE_JOB_ACTIVE, tmp),
        "delete.inBatch": _refusal(notices.DELETE_IN_BATCH, tmp),
        "delete.burning": _refusal(notices.DELETE_BURNING, tmp),
        "delete.changed": _refusal(notices.DELETE_CHANGED, tmp),
        "delete.unfinished": _held_file(tmp),
    }
