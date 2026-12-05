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

from backend.core import data_lock, render
from backend.core.damaged import ProblemLog
from backend.core.data_lock import DataFolderLock
from backend.core.notices import BATCH_BAD_NAME, BATCH_FOLDER_UNREADABLE, to_json
from backend.core.projects import ProjectStore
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


def _steady(value: Any) -> Any:
    """Without the time in the name of a file moved aside, and the id of a project, which follows
    its video's path. No fixture can hold either."""
    text = re.sub(r"damaged-[0-9]{8}-[0-9]{6}", "damaged-TIME", json.dumps(value))
    return json.loads(re.sub(r"projects/[0-9a-f]{16}", "projects/ID", text))


def _problems(found: dict[str, Entry], tmp: Path, log: ProblemLog) -> None:
    for told in log.all():
        first = told[0]
        if first.code in ("storage.partlyKept", "storage.folderLost"):
            found[first.code] = _steady(_entry(first.message, to_json(told[:1]), tmp))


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


def _projects_that_cannot_be_used(found: dict[str, Entry], tmp: Path) -> None:
    log = ProblemLog(tmp / "library")
    store = ProjectStore(tmp / "library" / "projects", log)
    video = tmp / "talk.mp4"
    video.write_bytes(b"x")
    stored = store.create(video)[0].folder / "project.json"
    stored.write_bytes(b"")
    store.create(video)
    [told] = log.all()
    found["project.setAside"] = _steady(_entry(told[0].message, to_json(told), tmp))
    stored.write_text('{"schema_version": 99}', encoding="utf-8")
    found["project.unreadable"] = _steady(_raised(lambda: store.create(video), tmp))


def _a_folder_and_a_name_a_batch_cannot_take(found: dict[str, Entry], tmp: Path) -> None:
    for said in (BATCH_FOLDER_UNREADABLE(error="Access is denied"), BATCH_BAD_NAME()):
        found[said.code] = _entry(said.message, to_json((said,)), tmp)


def _a_still_with_no_picture(found: dict[str, Entry], tmp: Path) -> None:
    def nothing(*_args: object) -> None:
        return None

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(render, "_run", nothing)
        patch.setattr(render, "find_tool", Path)
        grab = lambda: render.still(tmp / "talk.mp4", 9.0, tmp / "still.png", burn=None)  # noqa: E731
        found["player.stillNoPicture"] = _raised(grab, tmp)


def collect(tmp: Path) -> dict[str, Entry]:
    found: dict[str, Entry] = {}
    _a_still_with_no_picture(found, tmp)
    _projects_that_cannot_be_used(found, tmp)
    _a_folder_and_a_name_a_batch_cannot_take(found, tmp)
    _a_key_with_no_recorded_address(found, tmp)
    _a_storage_file_with_a_bad_entry(found, tmp)
    _a_storage_file_naming_a_relative_folder(found, tmp)
    _a_data_folder_that_cannot_be_locked(found, tmp)
    _a_damaged_queue_that_is_held(found, tmp)
    return found
