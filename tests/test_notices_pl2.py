"""The sentences of the second release polish batch (`tests/notice_scenarios_pl2.py`) as the
window receives them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from notice_scenarios_pl2 import collect

FIXTURE = Path(__file__).resolve().parents[1] / "app/src/i18n/notices.pl2.fixture.json"


def test_the_scenarios_still_send_what_the_window_fixture_holds(tmp_path: Path) -> None:
    stored: dict[str, dict[str, Any]] = json.loads(FIXTURE.read_text(encoding="utf-8"))

    now = collect(tmp_path)

    assert now == {k: {"text": v["text"], "notices": v["notices"]} for k, v in stored.items()}
