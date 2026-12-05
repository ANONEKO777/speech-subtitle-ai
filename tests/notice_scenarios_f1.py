"""The sentences of the pre-release fixes, raised the way the app raises them.

`app/src/i18n/notices.f1.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_f1.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows. Paths are written with `/`, so the fixture is the same on every system.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from backend.core import data_lock
from backend.core.data_lock import DataFolderLock
from backend.core.notices import notices_of, to_json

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


def collect(tmp: Path) -> dict[str, Entry]:
    found: dict[str, Entry] = {}
    _held_folder(found, tmp)
    return found
