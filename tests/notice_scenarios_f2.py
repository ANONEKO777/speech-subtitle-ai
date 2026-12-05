"""The sentences of the audit follow-ups, raised the way the app raises them.

`app/src/i18n/notices.f2.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_f2.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows. Paths are written with `/`, so the fixture is the same on every system.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from download_support import serve
from manage_support import Rig
from notice_scenarios_f1 import Entry, _entry, _raised  # pyright: ignore[reportPrivateUsage]

from backend.core import data_lock
from backend.core.damaged import ProblemLog
from backend.core.data_lock import DataFolderLock
from backend.core.notices import to_json
from backend.core.queue_store import open_queue
from backend.manager.secrets import LLM_KEY
from backend.manager.storage import set_aside_unreadable_config


def _a_key_with_no_recorded_address(found: dict[str, Entry], tmp: Path) -> None:
    (tmp / "keyless").mkdir()
    with serve() as origin:
        rig = Rig(tmp / "keyless", origin)
        llm = {
            "source": "builtin",
            "cloud_url": "https://api.example.invalid/v1",
            "cloud_model": "m",
        }
        rig.client.put("/api/settings", json={"llm": llm})
        rig.secrets.set(LLM_KEY, "sk-invented")
        cloud = {**llm, "source": "cloud", "cloud_consent": True}
        reply = rig.client.put("/api/settings", json={"llm": cloud}).json()
    found["settings.keyNoAddress"] = _entry(reply["detail"], reply["notices"], tmp)


def _a_storage_file_with_a_bad_entry(found: dict[str, Entry], tmp: Path) -> None:
    data = tmp / "partly"
    data.mkdir()
    folder = json.dumps({"models_dir": str(tmp / "models"), "theme": "dark"})
    (data / "storage.json").write_text(folder, encoding="utf-8")
    log = ProblemLog(data)
    set_aside_unreadable_config(data, log)
    _problems(found, tmp, log)


def _a_storage_file_naming_a_relative_folder(found: dict[str, Entry], tmp: Path) -> None:
    data = tmp / "relative"
    data.mkdir()
    (data / "storage.json").write_text('{"models_dir": "my models"}', encoding="utf-8")
    log = ProblemLog(data)
    set_aside_unreadable_config(data, log)
    _problems(found, tmp, log)


def _undated(value: Any) -> Any:
    """The name of a file moved aside carries the time, which no fixture can hold."""
    return json.loads(re.sub(r"damaged-[0-9]{8}-[0-9]{6}", "damaged-TIME", json.dumps(value)))


def _problems(found: dict[str, Entry], tmp: Path, log: ProblemLog) -> None:
    for told in log.all():
        first = told[0]
        if first.code in ("storage.partlyKept", "storage.folderLost"):
            found[first.code] = _undated(_entry(first.message, to_json(told[:1]), tmp))


def _denied(*_args: object) -> None:
    raise PermissionError(13, "Permission denied")


def _a_data_folder_that_cannot_be_locked(found: dict[str, Entry], tmp: Path) -> None:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(data_lock, "_open_lock", _denied)
        found["service.dataUnusable"] = _raised(lambda: DataFolderLock.acquire(tmp / "data"), tmp)


def _a_damaged_queue_that_is_held(found: dict[str, Entry], tmp: Path) -> None:
    queue = tmp / "held" / "queue.db"
    queue.parent.mkdir()
    queue.write_bytes(b"garbage!" * 512)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Path, "rename", _denied)
        opened = lambda: open_queue(queue, ProblemLog(queue.parent))  # noqa: E731
        found["queue.cannotSetAside"] = _raised(opened, tmp)


def collect(tmp: Path) -> dict[str, Entry]:
    found: dict[str, Entry] = {}
    _a_key_with_no_recorded_address(found, tmp)
    _a_storage_file_with_a_bad_entry(found, tmp)
    _a_storage_file_naming_a_relative_folder(found, tmp)
    _a_data_folder_that_cannot_be_locked(found, tmp)
    _a_damaged_queue_that_is_held(found, tmp)
    return found
