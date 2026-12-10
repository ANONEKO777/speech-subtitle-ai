from __future__ import annotations

import json
import threading
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_api import GUARD, Client, Rig, events, make_project, open_client, start_job, wait_status
from test_pipeline import SETTINGS, translation_reply
from test_resolve import install

from backend.core.model import Cue
from backend.core.pipeline import Cancelled, LlmSession
from backend.core.retranslate import LineResult, UnknownLines, translate_lines
from backend.core.translate import GlossaryEntry
from backend.llm import client as llm_client
from backend.llm.ask import RETRY_TEMPERATURE
from backend.llm.client import LLM_SEED, LlmConfig, Message
from backend.main import AppConfig, create_app
from backend.manager.resolve import Request, resolve

Reply = Callable[[Sequence[Message]], str]


def reply_with(text: str) -> Reply:
    """Every entry of the request gets `text`."""

    def reply(messages: Sequence[Message]) -> str:
        entries = json.loads(messages[1]["content"])["translate"]
        out = [{"id": e["id"], "zh": text} for e in entries]
        return json.dumps({"translations": out}, ensure_ascii=False)

    return reply


class Model(Rig):
    """A fake model that says which seed and temperature each request had."""

    def __init__(self) -> None:
        super().__init__()
        self.reply: Reply = lambda messages: translation_reply(messages, "新")
        self.seeds: list[int] = []
        self.temperatures: list[float] = []
        self.requests: list[dict[str, Any]] = []
        self.gate: threading.Event | None = None
        self.entered = threading.Event()

    def session(self, seed: int) -> LlmSession:
        def chat(messages: Sequence[Message], temperature: float) -> str:
            self.entered.set()
            if self.gate is not None:
                assert self.gate.wait(5)
            self.seeds.append(seed)
            self.temperatures.append(temperature)
            self.requests.append(
                {"system": messages[0]["content"], **json.loads(messages[1]["content"])}
            )
            return self.reply(messages)

        return LlmSession(chat, self.summarize, reseed=self.session)

    @contextmanager
    def open_llm(self, cancel: threading.Event) -> Generator[LlmSession]:
        self.llm_opened += 1
        try:
            yield self.session(0)
        finally:
            self.llm_closed += 1


def cues(*texts: str) -> list[Cue]:
    return [
        Cue(i, i * 3000, i * 3000 + 2500, f"Sentence number {i} is here.", zh)
        for i, zh in enumerate(texts)
    ]


def test_only_the_line_asked_for_changes_and_its_neighbours_are_the_context() -> None:
    model = Model()
    before = cues("第零句。", "第一句。", "", "第三句。")
    after, outcome = translate_lines(
        before, [1], model.session(0), SETTINGS, seed=77, cancel=threading.Event()
    )
    assert [c.zh for c in after] == ["第零句。", after[1].zh, "", "第三句。"]
    assert after[1].zh.startswith("新") and after[1].zh != before[1].zh
    assert [(line.id, line.result) for line in outcome.lines] == [(1, LineResult.CHANGED)]
    [request] = model.requests
    assert [entry["id"] for entry in request["translate"]] == [1]
    assert "Sentence number 0" in request["context_before"]
    assert "Sentence number 2" in request["context_after"]


def test_every_request_samples_with_the_seed_of_this_request_from_the_first_attempt() -> None:
    model = Model()
    translate_lines(
        cues("一。", "二。"), [0, 1], model.session(0), SETTINGS, seed=77, cancel=threading.Event()
    )
    assert model.seeds == [77, 77]
    assert all(t >= RETRY_TEMPERATURE > 0 for t in model.temperatures)


def test_the_glossary_of_the_settings_is_in_the_prompt() -> None:
    model = Model()
    settings = replace(SETTINGS, glossary=(GlossaryEntry("Sentence", "語句"),))
    translate_lines(cues("一。"), [0], model.session(0), settings, seed=1, cancel=threading.Event())
    assert '"Sentence" must be translated as "語句"' in model.requests[0]["system"]


def test_a_line_whose_replies_fail_the_checks_keeps_its_text_and_says_why() -> None:
    model = Model()
    model.reply = reply_with("Sentence number one is here.")
    before = cues("第零句。", "")
    after, outcome = translate_lines(
        before, [1], model.session(0), SETTINGS, seed=1, cancel=threading.Event()
    )
    assert after == before
    [line] = outcome.lines
    assert line.result is LineResult.KEPT and "could not be translated" in line.error
    assert [n.code for n in line.notices] == ["translate.cueFailed"]
    assert len(model.requests) > 1


def test_a_reply_equal_to_the_line_is_reported_as_the_same() -> None:
    model = Model()
    model.reply = reply_with("第一句的翻譯在這裡。")
    before = cues("第一句的翻譯在這裡。")
    after, outcome = translate_lines(
        before, [0], model.session(0), SETTINGS, seed=1, cancel=threading.Event()
    )
    assert after == before and outcome.lines[0].result is LineResult.SAME


def test_unknown_ids_are_refused_before_any_request() -> None:
    model = Model()
    with pytest.raises(UnknownLines):
        translate_lines(
            cues("一。"), [5], model.session(0), SETTINGS, seed=1, cancel=threading.Event()
        )
    assert model.requests == []


def failing_after(model: Model, answered: int) -> None:
    good = model.reply
    sent = 0

    def reply(messages: Sequence[Message]) -> str:
        nonlocal sent
        sent += 1
        if sent > answered:
            raise llm_client.LlmError("the model server is gone")
        return good(messages)

    model.reply = reply


def test_lines_done_before_the_model_failed_are_returned_and_the_rest_are_not_done() -> None:
    model = Model()
    failing_after(model, 2)
    before = cues("一。", "二。", "三。", "四。")
    after, outcome = translate_lines(
        before, [0, 1, 2, 3], model.session(0), SETTINGS, seed=1, cancel=threading.Event()
    )
    assert [(line.id, line.result) for line in outcome.lines] == [
        (0, LineResult.CHANGED),
        (1, LineResult.CHANGED),
        (2, LineResult.NOT_DONE),
        (3, LineResult.NOT_DONE),
    ]
    assert "the model server is gone" in outcome.lines[2].error
    assert [c.zh for c in after[2:]] == ["三。", "四。"] and after[0].zh != "一。"


def test_a_model_that_fails_at_the_first_line_fails_the_run() -> None:
    model = Model()
    failing_after(model, 0)
    with pytest.raises(llm_client.LlmError):
        translate_lines(
            cues("一。", "二。"),
            [0, 1],
            model.session(0),
            SETTINGS,
            seed=1,
            cancel=threading.Event(),
        )


def test_a_cancel_stops_before_the_next_request() -> None:
    model = Model()
    stop = threading.Event()
    stop.set()
    with pytest.raises(Cancelled):
        translate_lines(cues("一。"), [0], model.session(0), SETTINGS, seed=1, cancel=stop)
    assert model.requests == []


@pytest.fixture
def model() -> Model:
    return Model()


@pytest.fixture
def client(tmp_path: Path, model: Model) -> Generator[Client]:
    app = create_app(AppConfig(tmp_path / "data", GUARD, model.resolve))
    with open_client(app) as c:
        yield c


@pytest.fixture
def translated(client: Client, tmp_path: Path, model: Model) -> str:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"not a real video")
    pid = make_project(client, video)
    model.reply = lambda messages: translation_reply(messages, "舊")
    assert events(client, start_job(client, pid)["id"])[-1][0] == "done"
    model.reply = lambda messages: translation_reply(messages, "新")
    return pid


def subtitles(client: Client, pid: str) -> list[dict[str, Any]]:
    url = f"/api/projects/{pid}/subtitles?lang=bilingual&format=json&target_lang=zh-TW"
    return client.get(url).json()["cues"]


def put(client: Client, pid: str, cues: list[dict[str, Any]]) -> Any:
    fields = ("id", "start_ms", "end_ms", "en", "zh")
    body = {"cues": [{k: c[k] for k in fields} for c in cues]}
    return client.put(f"/api/projects/{pid}/subtitles?target_lang=zh-TW", json=body)


def retranslate(client: Client, pid: str, ids: list[int]) -> Any:
    return client.post(
        f"/api/projects/{pid}/retranslate", json={"target_lang": "zh-TW", "ids": ids}
    )


def test_a_line_translated_again_is_saved_as_an_edit_that_exports_and_undo_use(
    client: Client, translated: str
) -> None:
    pid = translated
    old = subtitles(client, pid)
    response = retranslate(client, pid, [old[1]["id"]])
    assert response.status_code == 202, response.text
    assert response.json()["kind"] == "retranslate"
    stream = events(client, response.json()["id"])
    assert stream[-1][0] == "done"
    assert stream[-1][1]["lines"] == [{"id": old[1]["id"], "result": "changed"}]
    progress = [d for kind, d in stream if kind == "progress"]
    assert progress[-1]["done"] == progress[-1]["total"] == 1
    new = subtitles(client, pid)
    assert new[1]["zh"].startswith("新") and [c["zh"] for c in new[:1] + new[2:]] == [
        c["zh"] for c in old[:1] + old[2:]
    ]
    assert client.get(f"/api/projects/{pid}/edits?target_lang=zh-TW").json()["ids"] == [
        old[1]["id"]
    ]
    srt = client.get(f"/api/projects/{pid}/subtitles?lang=zh&format=srt&target_lang=zh-TW").text
    assert new[1]["zh"].split("\n")[0] in srt
    assert put(client, pid, old).status_code == 200
    assert client.get(f"/api/projects/{pid}/edits?target_lang=zh-TW").json()["ids"] == []


def test_a_line_the_translator_left_empty_can_be_put_back_empty_after_it_was_translated_again(
    client: Client, translated: str, tmp_path: Path
) -> None:
    pid = translated
    folder = Path(client.get(f"/api/projects/{pid}").json()["folder"])
    path = folder / "subs.zh-TW.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["cues"][0]["zh"] = ""
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    old = subtitles(client, pid)
    assert events(client, retranslate(client, pid, [old[0]["id"]]).json()["id"])[-1][0] == "done"
    assert subtitles(client, pid)[0]["zh"]
    response = put(client, pid, old)
    assert response.status_code == 200, response.text
    assert subtitles(client, pid)[0]["zh"] == ""
    emptied = [old[0], {**old[1], "zh": ""}, *old[2:]]
    assert put(client, pid, emptied).status_code == 422


def test_a_cancelled_run_saves_nothing(client: Client, translated: str, model: Model) -> None:
    pid = translated
    old = subtitles(client, pid)
    model.gate = threading.Event()
    model.entered.clear()
    job = retranslate(client, pid, [c["id"] for c in old[:3]]).json()
    assert model.entered.wait(5)
    client.post(f"/api/jobs/{job['id']}/cancel")
    model.gate.set()
    wait_status(client, job["id"], "cancelled")
    assert subtitles(client, pid) == old
    assert client.get(f"/api/projects/{pid}/edits?target_lang=zh-TW").json()["ids"] == []


def test_a_model_that_fails_part_way_leaves_the_finished_lines_saved(
    client: Client, translated: str, model: Model
) -> None:
    pid = translated
    old = subtitles(client, pid)
    ids = [c["id"] for c in old]
    assert len(ids) >= 2
    failing_after(model, 1)
    job = retranslate(client, pid, ids).json()
    stream = events(client, job["id"])
    assert stream[-1][0] == "done"
    assert [line["result"] for line in stream[-1][1]["lines"]] == [
        "changed",
        *["not_done"] * (len(ids) - 1),
    ]
    new = subtitles(client, pid)
    assert new[0]["zh"].startswith("新") and new[1:] == old[1:]
    assert client.get(f"/api/projects/{pid}/edits?target_lang=zh-TW").json()["ids"] == [ids[0]]


def test_it_waits_for_the_job_of_another_project_and_the_library_does_not_follow_it(
    client: Client, translated: str, model: Model, tmp_path: Path
) -> None:
    other = tmp_path / "other.mp4"
    other.write_bytes(b"another video")
    second = make_project(client, other)
    model.hold = True
    running = start_job(client, second)
    assert model.in_asr.wait(5)
    response = retranslate(client, translated, [subtitles(client, translated)[0]["id"]])
    assert response.status_code == 202, response.text
    job = response.json()
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "queued"
    assert client.get("/api/projects").json()["running"] == str(other)
    assert client.get(f"/api/projects/{translated}").json()["active_job_kind"] == "retranslate"
    model.hold = False
    assert events(client, running["id"])[-1][0] == "done"
    assert events(client, job["id"])[-1][0] == "done"
    assert model.llm_opened == 3


def test_refusals(client: Client, translated: str, model: Model) -> None:
    pid = translated
    first_id, second_id = (c["id"] for c in subtitles(client, pid)[:2])
    assert retranslate(client, pid, [9999]).status_code == 422
    assert retranslate(client, pid, []).status_code == 422
    assert retranslate(client, pid, [True]).status_code == 422
    assert retranslate(client, "0" * 16, [first_id]).status_code == 404
    body = {"target_lang": "ja", "ids": [first_id]}
    other = client.post(f"/api/projects/{pid}/retranslate", json=body)
    assert other.status_code == 409
    model.gate = threading.Event()
    model.entered.clear()
    first = retranslate(client, pid, [first_id])
    assert model.entered.wait(5)
    assert retranslate(client, pid, [second_id]).status_code == 409
    model.gate.set()
    assert events(client, first.json()["id"])[-1][0] == "done"


def test_a_reseeded_session_of_the_resolver_sends_the_new_seed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(tmp_path)
    request = Request(user_data=tmp_path, llm="http://127.0.0.1:11434/v1/", llm_model="m")
    _, ports = resolve(request, tmp_path / "p")
    sent: list[object] = []

    def chat(config: LlmConfig, messages: Sequence[Message], **_: object) -> str:
        sent.append(config.extra_body.get("seed"))
        return "{}"

    monkeypatch.setattr(llm_client, "chat", chat)
    with ports.open_llm(threading.Event()) as llm:
        llm.translate([], 0.0)
        assert llm.reseed is not None
        llm.reseed(77).translate([], 0.0)
    assert sent == [LLM_SEED, 77]


def test_a_line_is_translated_again_with_the_term_lists_the_project_has_on(
    client: Client, translated: str, model: Model
) -> None:
    from backend.core.term_lists import TermChoice

    pid = translated
    entry = {"said": ["King Dedede"], "wanted": {"zh-TW": "帝帝帝大王"}}
    body = {"name": "Kirby", "entries": [entry]}
    list_id = client.post("/api/term-lists", json=body).json()["id"]
    assert (
        client.put(f"/api/projects/{pid}/term-lists", json={"lists": [list_id]}).status_code == 200
    )

    response = retranslate(client, pid, [subtitles(client, pid)[0]["id"]])
    assert events(client, response.json()["id"])[-1][0] == "done"

    assert model.seen[-1].terms == TermChoice((list_id,))
