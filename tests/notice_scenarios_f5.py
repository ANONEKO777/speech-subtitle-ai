"""The sentences of the second audit's robustness fixes, raised the way the app raises them.

`app/src/i18n/notices.f5.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_f5.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows.
"""

from __future__ import annotations

import errno
import json
from pathlib import Path
from typing import Any, cast

import pytest
from test_pipeline import SETTINGS, Fakes

from backend import main as app_main
from backend.api.deps import os_error_response
from backend.core.jobs import JobOptions
from backend.core.notices import Notice, to_json
from backend.core.pipeline import Ports, Settings
from backend.manager import profiles, resolve, switch
from backend.manager import registry as registry_module
from backend.manager.active import Compute
from backend.manager.context import build_context
from backend.manager.hardware import Hardware

Entry = dict[str, Any]

UNCHECKED = Hardware(None, None, None, 65536, 500000, gpu_probe_failed=True)


def _said(notice: Notice) -> Entry:
    return {"text": notice.message, "notices": to_json((notice,))}


def _system_errors(found: dict[str, Entry]) -> None:
    for name, error in (
        ("service.diskFull", OSError(errno.ENOSPC, "No space left on device")),
        ("service.operationFailed", OSError(errno.EIO, "I/O error")),
    ):
        reply = os_error_response(cast("Any", None), error)
        body = json.loads(bytes(reply.body))
        found[name] = {"text": body["detail"]["message"], "notices": body["notices"]}


def _unchecked_gpu(found: dict[str, Entry], tmp: Path) -> None:
    registry = registry_module.load()
    why = profiles.explain(profiles.select(UNCHECKED, registry), registry)
    [line] = [n for n in why.notices if n.code == "profile.why.gpuProbeFailed"]
    found["profile.why.gpuProbeFailed"] = _said(line)

    def resolved(_request: resolve.Request, _folder: Path) -> tuple[Settings, Ports]:
        return SETTINGS, Fakes().ports()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(resolve, "resolve", resolved)
        patch.setattr(app_main, "compute_for", lambda _data: Compute(True, True))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
        options = JobOptions("whispercpp", "qwen3-8b-q4_k_m", None, False, (), False, 20)
        [warning] = app_main.default_resolver(tmp)(options, tmp)[1].warnings
    found["run.gpuUnchecked"] = _said(warning)

    context = build_context(tmp / "data", detect_hardware=lambda: UNCHECKED)
    gpu_profile = profiles.ALL_PROFILES[profiles.ProfileId.GPU_8GB]
    [switched] = switch.warnings_for(context, gpu_profile)
    found["switch.gpuUnchecked"] = _said(switched)


def collect(tmp: Path) -> dict[str, Entry]:
    found: dict[str, Entry] = {}
    _system_errors(found)
    _unchecked_gpu(found, tmp)
    return found
