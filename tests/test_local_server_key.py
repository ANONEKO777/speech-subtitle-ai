"""Only this app may use the LLM server it starts. Another program or a web page on this PC can
reach a loopback port, so each start has its own key and no page's origin is admitted."""

from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from test_local_server import make_exe, make_gguf

from backend.llm.local_server import HOST, LlamaServer
from backend.manager import registry as registry_module
from backend.manager import resolve
from backend.manager.platforms import WIN_X64
from backend.manager.storage import Storage

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="llama-server is Windows only here")


def started(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[dict[str, Any], str, int]:
    """What one start gave the program: its arguments and key, the log, and the reply of a chat
    request without the key."""
    dump = tmp_path / "dump.json"
    monkeypatch.setenv("VST_FAKE_LLAMA_DUMP", str(dump))
    log = tmp_path / "server.log"
    with LlamaServer(make_exe(tmp_path), make_gguf(tmp_path), log_path=log) as running:
        url = f"http://{HOST}:{running.port}/v1/chat/completions"
        try:
            with urllib.request.urlopen(url, data=b"{}", timeout=5) as reply:
                status = reply.status
        except urllib.error.HTTPError as refused:
            status = refused.code
    return json.loads(dump.read_text(encoding="utf-8")), log.read_text("utf-8", "replace"), status


def test_each_start_has_its_own_key_and_a_request_without_it_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, _, refused = started(tmp_path, monkeypatch)
    second, _, _ = started(tmp_path, monkeypatch)

    assert len(first["key"]) >= 32
    assert first["key"] != second["key"]
    assert refused == 401


def test_the_key_is_on_no_command_line_and_in_no_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")

    given, log, _ = started(tmp_path, monkeypatch)

    assert given["key"]
    for seen in (" ".join(given["argv"]), log, caplog.text):
        assert given["key"] not in seen


def test_no_web_page_is_admitted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    given, _, _ = started(tmp_path, monkeypatch)

    argv = given["argv"]
    origins = argv[argv.index("--cors-origins") + 1]
    assert origins == "http://llama.invalid", "a name that no page can be served from"
    assert "--no-cors-credentials" in argv


def test_a_run_reaches_the_server_it_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    windows = registry_module.load(platform=WIN_X64)
    storage = Storage(tmp_path)
    for model_id in ("whisper-large-v3-turbo", "silero-vad-onnx-v6.2.3", "qwen3-8b-q4_k_m"):
        _put(storage.model_file(windows.models[model_id]))
    for rid in ("whispercpp-b5454-win-cpu", "llama.cpp-b12068-win-cpu"):
        runtime = windows.runtimes[rid]
        _put(storage.runtime_dir(runtime) / (runtime.executable or ""))
    fake = make_exe(tmp_path)

    class Faked(LlamaServer):
        def __init__(self, exe: Path, gguf: Path, **kwargs: Any) -> None:
            super().__init__(fake, gguf, **kwargs)

    monkeypatch.setattr(resolve, "LlamaServer", Faked)
    _, ports = resolve.resolve(resolve.Request(user_data=tmp_path, cpu=True), tmp_path / "p")

    with ports.open_llm(threading.Event()) as session:
        said = session.translate([{"role": "user", "content": "hello"}], 0.0)

    assert said == '{"ok": 1}'


def _put(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"model")
