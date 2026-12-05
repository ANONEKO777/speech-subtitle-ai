"""The sentences of the pre-release fixes, raised the way the app raises them.

`app/src/i18n/notices.f1.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_f1.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows. Paths are written with `/`, so the fixture is the same on every system.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from download_support import wait_until
from test_pipeline import SETTINGS, Fakes

from backend import main as app_main
from backend.core import data_lock
from backend.core.damaged import ProblemLog
from backend.core.data_lock import DataFolderLock
from backend.core.notices import Notice, notices_of, to_json
from backend.core.pipeline import run
from backend.core.queue_store import open_queue
from backend.manager import registry as registry_module
from backend.manager import storage_move
from backend.manager.download import Item, JobRunner, JobStatus, Plan, RetryPolicy
from backend.manager.secrets import MemorySecretStore, save_llm_key
from backend.manager.settings import AppSettings, LlmSettings, LlmSource, SettingsStore
from backend.manager.storage import Storage, set_aside_unreadable_config
from backend.manager.storage_move import MoveRunner

Entry = dict[str, Any]


def _entry(text: str, notices: object, tmp: Path) -> Entry:
    def plain(value: Any) -> Any:
        if isinstance(value, str):
            return value.replace(str(tmp), "<tmp>").replace("\\", "/")
        if isinstance(value, dict):
            return {k: plain(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
        if isinstance(value, list):
            return [plain(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
        return value

    return {"text": plain(text), "notices": plain(notices)}


def _raised(call: Callable[[], object], tmp: Path) -> Entry:
    try:
        call()
    except Exception as exc:
        return _entry(str(exc), to_json(notices_of(exc)), tmp)
    raise AssertionError("nothing was raised")


def _held_folder(found: dict[str, Entry], tmp: Path) -> None:
    held = DataFolderLock.acquire(tmp / "data")
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(data_lock, "WAIT_S", 0.0)
            found["service.dataInUse"] = _raised(lambda: DataFolderLock.acquire(tmp / "data"), tmp)
    finally:
        held.release()


def _one_folder_two_names(found: dict[str, Entry], tmp: Path) -> None:
    registry = registry_module.load()
    model = next(iter(registry.models.values()))
    old = tmp / "models"
    (old / model.id).mkdir(parents=True)
    (old / model.id / model.file).write_bytes(b"x")
    other = tmp / "other"
    other.mkdir()
    runner = MoveRunner(Storage(tmp / "moving"), registry, lambda: False)
    (other / model.id).mkdir()

    def another_name(_source: Path, _dest: Path) -> bool:
        return True  # as for a junction or a share of one folder, without making either

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(storage_move, "_same_file_by_another_name", another_name)
        found["move.sameDirectory"] = _raised(lambda: runner.start(old, other), tmp)


def _damaged_files(found: dict[str, Entry], tmp: Path) -> None:
    data = tmp / "damaged"
    data.mkdir()
    (data / "storage.json").write_bytes(b"")
    (data / "queue.db").write_bytes(b"garbage!" * 512)
    log = ProblemLog(data)
    open_queue(data / "queue.db", log).close()
    set_aside_unreadable_config(data, log)
    for problem in log.all():
        said = problem[0]
        moved = str(said.params["moved"])
        settled = re.sub(r"\d{8}-\d{6}", "20260101-000000", moved)
        message = said.message.replace(moved, settled)
        notice = Notice(said.code, {**said.params, "moved": settled}, message)
        found[said.code] = _entry(message, to_json([notice]), tmp)


def _a_run_that_would_destroy(found: dict[str, Entry], tmp: Path) -> None:
    mine = tmp / "my videos"
    mine.mkdir()
    (mine / "zh-TW.srt").write_text("mine", encoding="utf-8")
    (mine / "audio.wav").write_bytes(b"mine")
    other = tmp / "talk.mp4"
    other.write_bytes(b"x")
    for code, video in (
        ("run.folderNotAProject", other),
        ("run.inputIsOutput", mine / "audio.wav"),
    ):
        found[code] = _raised(lambda v=video: run(v, mine, SETTINGS, Fakes().ports()), tmp)


def _a_key_for_another_address(found: dict[str, Entry], tmp: Path) -> None:
    data = tmp / "keyed"
    data.mkdir()
    cloud = LlmSettings(
        source=LlmSource.CLOUD,
        cloud_url="https://api.example.invalid/v1",
        cloud_model="m",
        cloud_consent=True,
    )
    SettingsStore(data).save(AppSettings(llm=cloud))
    secrets = MemorySecretStore()
    save_llm_key(secrets, "sk-invented", "https://other.example.invalid/v1")

    def the_store(_data: Path) -> MemorySecretStore:
        return secrets

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(app_main, "default_secret_store", the_store)
        found["refuse.keyForOtherAddress"] = _raised(
            lambda: app_main._configured_llm(data),  # pyright: ignore[reportPrivateUsage]
            tmp,
        )


def _no_network(found: dict[str, Entry], tmp: Path) -> None:
    def refused(request: urllib.request.Request, timeout: float) -> Any:
        raise urllib.error.URLError("getaddrinfo failed")

    downloads = JobRunner(policy=RetryPolicy(backoff_s=30, max_backoff_s=30), opener=refused)
    item = Item("http://offline.invalid/m.bin", tmp / "net" / "m.bin", "0" * 64, 10)
    job = downloads.submit(Plan("m", (item,)))
    waiting: list[JobStatus] = []

    def said() -> bool:
        status = downloads.status(job.id)
        assert status is not None
        waiting[:] = [status]
        return status.note is not None

    wait_until(said)
    downloads.cancel(job.id)
    note = waiting[0].note
    assert note is not None
    found["download.waiting"] = _entry(note, to_json(waiting[0].note_notices), tmp)


def collect(tmp: Path) -> dict[str, Entry]:
    found: dict[str, Entry] = {}
    _held_folder(found, tmp)
    _one_folder_two_names(found, tmp)
    _damaged_files(found, tmp)
    _a_run_that_would_destroy(found, tmp)
    _a_key_for_another_address(found, tmp)
    _no_network(found, tmp)
    return found
