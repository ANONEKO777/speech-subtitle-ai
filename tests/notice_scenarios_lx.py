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
from test_pipeline import SETTINGS, Fakes

from backend import main as app_main
from backend.core import render
from backend.core.fonts import burn_font
from backend.core.jobs import JobOptions
from backend.core.notices import Notice, notices_of, to_json
from backend.core.pipeline import Ports, Settings
from backend.manager import profiles, resolve, selftest
from backend.manager import registry as registry_module
from backend.manager.active import Compute
from backend.manager.hardware import Hardware
from backend.manager.platforms import LINUX_X64
from backend.manager.profiles import Device

NO_GPU = Hardware(None, None, None, 65536, 500000, LINUX_X64)
UNCHECKED = Hardware(None, None, None, 65536, 500000, LINUX_X64, gpu_probe_failed=True)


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


def _said(notice: Notice) -> Entry:
    return {"text": notice.message, "notices": to_json((notice,))}


def _without_a_gpu(found: dict[str, Entry], tmp: Path) -> None:
    """What a Linux machine with no card the app reads (an Intel GPU, or none) is told."""
    registry = registry_module.load(platform=LINUX_X64)
    for hardware, code in (
        (NO_GPU, "profile.why.noGpuLinux"),
        (UNCHECKED, "profile.why.gpuProbeFailedLinux"),
    ):
        why = profiles.explain(profiles.select(hardware, registry), registry)
        [line] = [n for n in why.notices if n.code == code]
        found[code] = _said(line)

    def resolved(_request: resolve.Request, _folder: Path) -> tuple[Settings, Ports]:
        return SETTINGS, Fakes().ports()

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sys, "platform", "linux")
        mp.setattr(resolve, "resolve", resolved)
        mp.setattr(app_main, "compute_for", lambda _data: Compute(True, True))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
        options = JobOptions("whispercpp", "qwen3-8b-q4_k_m", None, False, (), False, 20)
        [warning] = app_main.default_resolver(tmp)(options, tmp)[1].warnings
    found["run.gpuUncheckedLinux"] = _said(warning)


def collect(tmp: Path) -> dict[str, Entry]:
    found: dict[str, Entry] = {}
    _without_a_gpu(found, tmp)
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
