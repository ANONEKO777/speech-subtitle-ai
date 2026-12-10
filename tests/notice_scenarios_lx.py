"""The sentences only Linux says, with their notices.

`app/src/i18n/notices.lx.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_lx.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from notice_scenarios import _cues, _encoder, _no_encoder, _no_font  # pyright: ignore[reportPrivateUsage]
from notice_scenarios_f1 import Entry, _entry, _raised  # pyright: ignore[reportPrivateUsage]

from backend.core import render
from backend.core.fonts import burn_font
from backend.core.notices import notices_of, to_json
from backend.manager import selftest
from backend.manager.profiles import Device


def _probe(stage: str, printed: str, tmp: Path) -> Entry:
    """What the self-test says of a Vulkan program that printed `printed`."""

    def command(argv: list[str], _paths: object) -> list[str]:
        return argv

    @contextmanager
    def launch(_models: object, _paths: object) -> Generator[SimpleNamespace]:
        yield SimpleNamespace(work=tmp, command=command, folder=None)

    def run(*_args: object, **_kwargs: object) -> str:
        return printed

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(selftest, "launch", launch)
        mp.setattr(selftest, "_run", run)
        try:
            said = selftest.real_probe(stage, tmp / "p", tmp / "m", Device.VULKAN, 1.0)
        except selftest.ProbeFailed as exc:
            return _entry(str(exc), to_json(notices_of(exc)), tmp)
    return _entry(said.message, to_json([said]), tmp)


def collect(tmp: Path) -> dict[str, Entry]:
    found: dict[str, Entry] = {}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sys, "platform", "linux")
        found["font.japaneseLinux"] = _raised(lambda: burn_font(_cues("日本語です"), _no_font), tmp)
        found["font.chineseLinux"] = _raised(
            lambda: burn_font(_cues("中文字幕", lang="zh"), _no_font), tmp
        )
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv("VST_SIMULATE_NO_H264", raising=False)
        mp.setattr(render.subprocess, "run", _no_encoder)
        shown = _encoder("linux")
        found["encoder.linux"] = {"text": shown["text"], "notices": shown["notices"]}
        render._video_encoder.cache_clear()  # pyright: ignore[reportPrivateUsage]
    found["selftest.vulkan.whisperOnCpu"] = _probe("asr", "whisper_init: using CPU", tmp)
    found["selftest.vulkan.noDevice"] = _probe("llm", "Available devices:", tmp)
    found["selftest.vulkan.seen"] = _probe("llm", "Vulkan0: llvmpipe (1024 MiB)", tmp)
    return found
