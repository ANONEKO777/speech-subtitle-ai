"""The sentences of the second release polish batch, with their notices.

`app/src/i18n/notices.pl2.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_pl2.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows.
"""

from __future__ import annotations

import errno
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from notice_scenarios_f1 import Entry, _raised  # pyright: ignore[reportPrivateUsage]
from test_queue import options_for

from backend.core import project_folders
from backend.core.damaged import ProblemLog
from backend.core.notices import noticed
from backend.core.project_folders import Folders, commit
from backend.core.queue_store import QueueStore, open_queue


def collect(tmp: Path) -> dict[str, Entry]:
    folders = Folders(tmp / "0123456789abcdef")
    folders.staging.mkdir()

    def full(src: Path, dst: Path) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(project_folders, "rename_with_retry", full)
        no_space = _raised(lambda: commit(folders), tmp)

    queue = tmp / "queue.db"
    store = QueueStore(queue)
    store.add("talk.mp4", "p", options_for("zh-TW"), None, 1)
    store.close()
    with closing(sqlite3.connect(queue)) as db, db:
        db.execute("UPDATE items SET options = 'not json'")
    problems = ProblemLog(tmp)
    open_queue(queue, problems).close()
    [[told]] = problems.all()

    def said() -> None:
        raise noticed(ValueError, told)

    return {
        "queue.rowsUnreadable": _raised(said, tmp),
        "rerun.swapNoSpace": no_space,
    }
