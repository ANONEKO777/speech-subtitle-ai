"""The sentences of playlists, with their notices.

`app/src/i18n/notices.v3p.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_v3p.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from notice_scenarios_f1 import Entry, _raised  # pyright: ignore[reportPrivateUsage]

from backend.core import damaged, playlists
from backend.core.damaged import ProblemLog
from backend.core.notices import PLAYLIST_NOT_JOINED, noticed
from backend.core.playlists import PLAYLISTS_FILE, PlaylistStore


def _stamp(_format: str, *_when: object) -> str:
    return "20261210-120000"


def _damaged(tmp: Path) -> Path:
    folder = tmp / "data"
    folder.mkdir(exist_ok=True)
    (folder / PLAYLISTS_FILE).write_text("{", encoding="utf-8")
    return folder


def _set_aside(tmp: Path) -> Entry:
    folder = _damaged(tmp)
    problems = ProblemLog(folder)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(damaged.time, "strftime", _stamp)
        PlaylistStore(folder, problems)
    [[told]] = problems.all()

    def said() -> None:
        raise noticed(ValueError, told)

    return _raised(said, tmp)


def _cannot_set_aside(tmp: Path) -> Entry:
    folder = _damaged(tmp)

    def held(path: Path, companions: tuple[str, ...] = ()) -> Path:
        raise PermissionError("another program has it open")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(playlists, "set_aside", held)
        return _raised(lambda: PlaylistStore(folder, ProblemLog(folder)), tmp)


def _not_joined(tmp: Path) -> Entry:
    def said() -> None:
        raise noticed(OSError, PLAYLIST_NOT_JOINED(video=str(tmp / "talk.mp4"), error="disk full"))

    return _raised(said, tmp)


def collect(tmp: Path) -> dict[str, Entry]:
    found = {
        "playlists.setAside": _set_aside(tmp),
        "playlists.cannotSetAside": _cannot_set_aside(tmp),
        "playlists.notJoined": _not_joined(tmp),
    }
    store = PlaylistStore(tmp, ProblemLog(tmp))
    store.create("Kirby")
    found["playlists.nameTaken"] = _raised(lambda: store.create(" kirby "), tmp)
    found["playlists.unknown"] = _raised(lambda: store.get("0123abcd"), tmp)
    return found
