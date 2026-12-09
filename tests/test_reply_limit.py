"""A translation reply on the app's own llama-server has a limit, so a reply that repeats itself
is stopped, and a reply stopped there is asked again and never used."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import TracebackType
from typing import Any

import pytest

from backend.core import translate
from backend.core.model import Cue
from backend.manager import resolve as resolve_module
from backend.manager.resolve import Request, resolve
from tests.test_chinese import SMALL_GPU
from tests.test_resolve import install
from tests.test_translate import make_cues, send, serve


def entries(body: dict[str, Any]) -> list[dict[str, Any]]:
    return json.loads(body["messages"][1]["content"])["translate"]


def reply(items: list[dict[str, Any]], finish: str = "stop") -> dict[str, object]:
    text = json.dumps(
        {"translations": [{"id": i["id"], "zh": f"第{i['id']}句在這裡。"} for i in items]},
        ensure_ascii=False,
    )
    message = {"role": "assistant", "content": text}
    return {"choices": [{"message": message, "finish_reason": finish}]}


def translate_locally(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    answer: Callable[[int, dict[str, Any]], dict[str, object]],
    cues: list[Cue],
    source: str = "en",
) -> tuple[list[Cue], list[dict[str, Any]]]:
    """Translate `cues` the way a job does with the local model, with `answer` in the place of
    llama-server, and return the result with the body of every request."""
    install(tmp_path)
    bodies: list[dict[str, Any]] = []

    def handle(handler: BaseHTTPRequestHandler, raw: bytes) -> None:
        bodies.append(json.loads(raw))
        send(handler, 200, answer(len(bodies), bodies[-1]))

    with serve(handle) as server:

        class Running:
            base_url = server.url
            api_key = ""

            def __init__(self, *_: object, **__: object) -> None: ...

            def __enter__(self) -> Running:
                return self

            def __exit__(
                self,
                kind: type[BaseException] | None,
                error: BaseException | None,
                trace: TracebackType | None,
            ) -> None: ...

        monkeypatch.setattr(resolve_module, "LlamaServer", Running)
        request = Request(user_data=tmp_path, source_lang=source)
        settings, ports = resolve(request, tmp_path / "p", lambda: SMALL_GPU)
        with ports.open_llm(threading.Event()) as session:
            done = translate.run(
                cues,
                session.translate,
                chat_for=session.translate_for,
                lang=settings.lang,
                source=settings.source,
                keep_english=True,
            )
    return done, bodies


def test_the_limit_of_a_local_request_grows_with_the_cues_it_asks_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, bodies = translate_locally(
        tmp_path, monkeypatch, lambda _, body: reply(entries(body)), make_cues(13)
    )
    assert [(len(entries(b)), b["max_tokens"]) for b in bodies] == [
        (10, translate.reply_limit(10)),
        (3, translate.reply_limit(3)),
    ]


def test_the_limit_clears_the_longest_healthy_reply_seen_by_far() -> None:
    longest_seen = {1: 51, 3: 125, 5: 208, 10: 655}
    for cues, tokens in longest_seen.items():
        assert translate.reply_limit(cues) > 3 * tokens


def test_a_chinese_talk_keeps_its_own_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cues = [Cue(1, 0, 1500, "我們開發軟體。", "", "zh")]
    _, bodies = translate_locally(
        tmp_path, monkeypatch, lambda _, body: reply(entries(body)), cues, source="zh"
    )
    assert bodies[0]["max_tokens"] == 2048


def test_a_cut_reply_is_asked_again_without_being_sent_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def answer(call: int, body: dict[str, Any]) -> dict[str, object]:
        return reply(entries(body), "length" if call == 1 else "stop")

    done, bodies = translate_locally(tmp_path, monkeypatch, answer, make_cues(2))
    assert [cue.zh for cue in done] == ["第1句在這裡。", "第2句在這裡。"]
    assert len(bodies) == 2
    assert [m["role"] for m in bodies[1]["messages"]] == ["system", "user", "user"]
    assert "cut off" in bodies[1]["messages"][2]["content"]


def test_a_reply_that_is_cut_every_time_ships_no_line_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done, bodies = translate_locally(
        tmp_path, monkeypatch, lambda _, body: reply(entries(body), "length"), make_cues(2)
    )
    assert [cue.zh for cue in done] == [cue.src for cue in done]
    assert {len(entries(b)) for b in bodies} == {2, 1}
