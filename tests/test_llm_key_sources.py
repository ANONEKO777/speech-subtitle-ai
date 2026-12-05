"""Which sources of the language model are sent a key. Every key here is invented."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from test_resolve import install

from backend.api.jobs import JobBody
from backend.core.pipeline import Ports
from backend.main import default_resolver
from backend.manager.profiles import ProfileId
from backend.manager.resolve import Request, resolve
from backend.manager.settings import AppSettings, LlmSettings, LlmSource, SettingsStore

ENV_KEY = "sk-INVENTED-left-in-the-environment"


class Recorder:
    """An OpenAI-compatible endpoint that keeps the Authorization header of each chat."""

    def __init__(self) -> None:
        self.auth: list[str | None] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_POST(self) -> None:
                outer.auth.append(self.headers.get("Authorization"))
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                reply = {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
                payload = json.dumps(reply).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def endpoint(monkeypatch: pytest.MonkeyPatch) -> Iterator[Recorder]:
    monkeypatch.setenv("VST_LLM_API_KEY", ENV_KEY)
    recorder = Recorder()
    yield recorder
    recorder.server.shutdown()
    recorder.server.server_close()


def ask(ports: Ports) -> None:
    with ports.open_llm(threading.Event()) as session:
        session.translate([{"role": "user", "content": "hello"}], 0.0)


def test_a_job_of_the_service_does_not_send_ollama_the_key_in_the_environment(
    tmp_path: Path, endpoint: Recorder
) -> None:
    install(tmp_path)
    ollama = LlmSettings(source=LlmSource.OLLAMA, ollama_url=endpoint.url, ollama_model="m")
    # A chosen profile: a PC without a GPU would otherwise ask for the CPU engine.
    SettingsStore(tmp_path).save(AppSettings(profile=ProfileId.GPU_8GB, llm=ollama))

    _, ports = default_resolver(tmp_path)(JobBody().options(), tmp_path / "p")
    ask(ports)

    assert endpoint.auth == [None]


@pytest.mark.parametrize(
    ("named", "sent"), [("VST_LLM_API_KEY", f"Bearer {ENV_KEY}"), (None, None)]
)
def test_the_environment_is_read_only_when_the_caller_names_the_variable(
    tmp_path: Path, endpoint: Recorder, named: str | None, sent: str | None
) -> None:
    install(tmp_path)
    request = Request(user_data=tmp_path, llm=f"{endpoint.url}/v1", llm_model="m")
    if named is not None:
        request = replace(request, llm_key_env=named)

    ask(resolve(request, tmp_path / "p")[1])

    assert endpoint.auth == [sent]
