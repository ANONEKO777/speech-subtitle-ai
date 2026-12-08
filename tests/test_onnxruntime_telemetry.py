"""ONNX Runtime ships with telemetry on (its Privacy.md). The voice detector is the only code that
loads it, and it applies both run-time switches that file documents."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOADER = "backend/core/vad.py"

STAND_IN = """
import os

import numpy

CALLS = ["import ORT_DISABLE_TELEMETRY=" + str(os.environ.get("ORT_DISABLE_TELEMETRY"))]


def disable_telemetry_events():
    CALLS.append("disable_telemetry_events")


class SessionOptions:
    pass


class InferenceSession:
    def __init__(self, *args, **kwargs):
        CALLS.append("session")

    def run(self, outputs, feeds):
        return numpy.zeros((1, 1), numpy.float32), feeds["state"]
"""

DRIVER = """
import json, sys
from pathlib import Path
from backend.core import vad

wav, model = Path(sys.argv[1]), Path(sys.argv[2])
vad.split(wav, model)
vad.split_at_pauses(wav, model)
vad.speech_seconds([wav], model)
print(json.dumps(sys.modules["onnxruntime"].CALLS))
"""


def test_every_way_into_the_voice_detector_applies_both_switches_before_a_session(tmp_path: Path):
    (tmp_path / "onnxruntime.py").write_text(STAND_IN, encoding="utf-8")
    model = tmp_path / "model.onnx"
    model.write_bytes(b"the stand-in never reads it")
    wav = tmp_path / "silence.wav"
    with wave.open(str(wav), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16_000)
        out.writeframes(bytes(2 * 16_000))
    env = {k: v for k, v in os.environ.items() if k != "ORT_DISABLE_TELEMETRY"}
    env["PYTHONPATH"] = os.pathsep.join((str(tmp_path), str(ROOT)))

    ran = subprocess.run(  # noqa: S603
        [sys.executable, "-c", DRIVER, str(wav), str(model)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert ran.returncode == 0, ran.stderr
    calls: list[str] = json.loads(ran.stdout)
    assert calls[0] == "import ORT_DISABLE_TELEMETRY=1"
    assert calls.count("session") == 3
    for at, call in enumerate(calls):
        if call == "session":
            assert calls[at - 1] == "disable_telemetry_events", calls


def _loads_onnxruntime(source: str) -> bool:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        elif isinstance(node, ast.Call) and node.args:
            called = ast.unparse(node.func).rsplit(".", 1)[-1]
            first = node.args[0]
            if called not in ("import_module", "__import__", "importorskip"):
                continue
            names = [str(first.value)] if isinstance(first, ast.Constant) else []
        else:
            continue
        if any(name.split(".")[0] == "onnxruntime" for name in names):
            return True
    return False


def test_the_import_check_sees_every_way_of_writing_it():
    for line in (
        "import onnxruntime",
        "import onnxruntime as ort",
        "from onnxruntime.capi import _pybind_state",
        "importlib.import_module('onnxruntime')",
        "__import__('onnxruntime.capi')",
    ):
        assert _loads_onnxruntime(line), line
    assert not _loads_onnxruntime("import onnx\nimport_module('numpy')\nx = 'onnxruntime'")


def test_only_the_voice_detector_loads_onnxruntime():
    """Another load site would skip the switches. Load it through `backend.core.vad`."""
    loaders = [
        path.relative_to(ROOT).as_posix()
        for top in ("backend", "scripts", "installer", "tests")
        for path in sorted((ROOT / top).rglob("*.py"))
        if "build" not in path.relative_to(ROOT).parts
        and path.name != Path(__file__).name
        and _loads_onnxruntime(path.read_text(encoding="utf-8-sig"))
    ]
    assert loaders == [LOADER]
