"""The sentences of the audit follow-ups, raised the way the app raises them.

`app/src/i18n/notices.f2.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_f2.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows. Paths are written with `/`, so the fixture is the same on every system.
"""

from __future__ import annotations

from pathlib import Path

from download_support import serve
from manage_support import Rig
from notice_scenarios_f1 import Entry, _entry  # pyright: ignore[reportPrivateUsage]

from backend.manager.secrets import LLM_KEY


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


def collect(tmp: Path) -> dict[str, Entry]:
    found: dict[str, Entry] = {}
    _a_key_with_no_recorded_address(found, tmp)
    return found
