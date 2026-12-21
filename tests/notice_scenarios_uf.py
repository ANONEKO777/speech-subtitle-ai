"""The sentence of a VAD model that cannot be loaded, with its notice.

`app/src/i18n/notices.uf.fixture.json` holds, for each scenario, the text and notices this module
produces now (`tests/test_notices_uf.py` keeps them equal) and `zh`, what a window in Traditional
Chinese shows.
"""

from __future__ import annotations

import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from notice_scenarios_f1 import Entry, _raised  # pyright: ignore[reportPrivateUsage]

from backend.core import vad


def _unloadable(path: str, **_: object) -> object:
    raise RuntimeError("Protobuf parsing failed.")


def collect(tmp: Path) -> dict[str, Entry]:
    wav = tmp / "talk.wav"
    with wave.open(str(wav), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(16000)
        writer.writeframes(bytes(32000))
    model = tmp / "silero_vad.onnx"
    model.write_bytes(b"not a model")
    fake = SimpleNamespace(
        SessionOptions=SimpleNamespace, InferenceSession=_unloadable, disable_telemetry_events=int
    )
    with mock.patch.object(vad, "_onnxruntime", return_value=fake):
        return {"resolve.vadDamaged": _raised(lambda: vad.frame_probs(wav, model), tmp)}
