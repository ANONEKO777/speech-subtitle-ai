"""A summary that never finished can be made on its own: the app closed during that step, or the
step failed. The translation, and what a person corrected in it, is never made again for it."""

from __future__ import annotations

import time
from collections.abc import Generator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_api import GUARD, Rig, events, make_project, open_client, start_job, wait_status

from backend.core.jobs import JobOptions
from backend.core.model import Step, StepState, StepStatus
from backend.core.pipeline import PROJECT_JSON, Ports, Settings
from backend.core.subtitle_io import parse_project, render_project
from backend.llm.client import LlmError, Message
from backend.main import AppConfig, create_app


class Summarizing(Rig):
    """Fake engines whose summary can be made to fail, and whose settings can change."""

    fail_summary = False
    llm_identity = ""

    def summarize(self, messages: Sequence[Message], temperature: float) -> str:
        if self.fail_summary:
            raise LlmError("the server went away", retryable=False)
        return super().summarize(messages, temperature)

    def resolve(self, options: JobOptions, folder: Path) -> tuple[Settings, Ports]:
        settings, ports = super().resolve(options, folder)
        if self.llm_identity:
            settings = replace(settings, llm_identity=self.llm_identity)
        return settings, ports


@pytest.fixture
def rig() -> Summarizing:
    return Summarizing()


@pytest.fixture
def client(tmp_path: Path, rig: Summarizing) -> Generator[Any]:
    app = create_app(AppConfig(tmp_path / "data", GUARD, rig.resolve))
    with open_client(app) as c:
        yield c


@pytest.fixture
def pid(client: Any, tmp_path: Path) -> str:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"not a real video")
    return make_project(client, video)


def _failed_summary(client: Any, rig: Summarizing, pid: str) -> None:
    rig.fail_summary = True
    job = start_job(client, pid)
    wait_status(client, job["id"], "failed")
    rig.fail_summary = False


def _summary(client: Any, pid: str) -> int:
    return client.get(f"/api/projects/{pid}/summary", params={"lang": "zh-TW"}).status_code


def test_it_makes_only_the_summary(client: Any, rig: Summarizing, pid: str) -> None:
    _failed_summary(client, rig, pid)
    assert _summary(client, pid) != 200
    speech, translations = rig.transcribed, rig.translate_calls
    # a full run would now translate again: another model is configured
    rig.llm_identity = "another-model|build"

    job = start_job(client, pid, summary_only=True, target_lang="zh-TW")
    done = wait_status(client, job["id"], "done")

    assert _summary(client, pid) == 200
    assert (rig.transcribed, rig.translate_calls) == (speech, translations)
    assert done["overall"] == 1.0
    progress = [data for name, data in events(client, job["id"]) if name == "progress"]
    assert {data["step"] for data in progress} == {"summarize"}
    assert progress[0]["overall"] == 0.0, "the bar of this job starts at the start"
    project = client.get(f"/api/projects/{pid}").json()
    assert project["languages"]["zh-TW"]["translate"]["status"] == "done"


def test_a_summary_cut_off_by_closing_the_app_can_be_made(
    client: Any, rig: Summarizing, pid: str, tmp_path: Path
) -> None:
    _failed_summary(client, rig, pid)
    path = next((tmp_path / "data").rglob(PROJECT_JSON))
    project = parse_project(path.read_text("utf-8"))
    left = StepState(StepStatus.RUNNING, 1, None, project.steps[Step.SUMMARIZE].key)
    path.write_text(render_project(project.with_step(Step.SUMMARIZE, left)), "utf-8")

    job = start_job(client, pid, summary_only=True, target_lang="zh-TW")
    wait_status(client, job["id"], "done")

    assert _summary(client, pid) == 200


def test_it_is_refused_without_a_finished_translation(client: Any, pid: str) -> None:
    reply = client.post(
        f"/api/projects/{pid}/jobs", json={"summary_only": True, "target_lang": "zh-TW"}
    )

    assert reply.status_code == 409
    assert reply.json()["notices"][0]["code"] == "cues.noTranslation"


def test_a_batch_item_cannot_ask_for_it(client: Any, tmp_path: Path) -> None:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"not a real video")

    reply = client.post(
        "/api/queue/items",
        json={"items": [{"path": str(video)}], "options": {"summary_only": True}},
    )

    assert reply.status_code == 422


def _queued(client: Any, video: Path) -> dict[str, Any]:
    reply = client.post("/api/queue/items", json={"items": [{"path": str(video)}]})
    assert reply.status_code == 201, reply.text
    return reply.json()["added"][0]


def _item_when(client: Any, state: str) -> dict[str, Any]:
    deadline = time.monotonic() + 15
    while True:
        [item] = client.get("/api/queue").json()["items"]
        if item["state"] == state:
            return item
        assert time.monotonic() < deadline, item
        time.sleep(0.02)


def test_a_batch_item_whose_summary_alone_failed_says_its_subtitles_are_ready(
    client: Any, rig: Summarizing, tmp_path: Path
) -> None:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"not a real video")
    rig.fail_summary = True

    pid = _queued(client, video)["project_id"]
    item = _item_when(client, "failed")

    assert item["subtitles_summary"] == "missing"
    assert item["last_error"].startswith("summarize")
    library = client.get("/api/projects").json()
    assert [p["id"] for p in library["projects"]] == [pid]
    assert library["unfinished"] == []
    assert client.get(f"/api/projects/{pid}/subtitles").status_code == 200


def test_a_summary_made_by_hand_is_told_to_the_batch_item_that_lacked_it(
    client: Any, rig: Summarizing, tmp_path: Path
) -> None:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"not a real video")
    rig.fail_summary = True
    pid = _queued(client, video)["project_id"]
    _item_when(client, "failed")
    rig.fail_summary = False
    log = client.app.state.queue.events
    seen = len(log.snapshot())

    job = start_job(client, pid, summary_only=True, target_lang="zh-TW")
    wait_status(client, job["id"], "done")

    def told() -> list[object]:
        return [e.data.get("subtitles_summary") for e in log.snapshot()[seen:] if e.kind == "item"]

    deadline = time.monotonic() + 10
    while "done" not in told():
        assert time.monotonic() < deadline, told()
        time.sleep(0.02)
    [item] = client.get("/api/queue").json()["items"]
    assert (item["state"], item["subtitles_summary"]) == ("failed", "done")


def _finished_counts(client: Any, reports: int = 1) -> dict[str, int]:
    """The counts of the latest "queue finished" report, once there are `reports` of them."""
    deadline = time.monotonic() + 15
    while True:
        done = [e for e in client.app.state.queue.events.snapshot() if e.kind == "done"]
        if len(done) >= reports:
            counts = done[-1].data["counts"]
            return {key: counts.get(key, 0) for key in ("done", "failed", "no_summary")}
        assert time.monotonic() < deadline, done
        time.sleep(0.02)


def test_the_finished_report_counts_finished_subtitles_as_done_and_names_the_missing_summary(
    client: Any, rig: Summarizing, tmp_path: Path
) -> None:
    first, second = tmp_path / "talk.mp4", tmp_path / "other.mp4"
    first.write_bytes(b"not a real video")
    second.write_bytes(b"another one")
    rig.fail_summary = True
    pid = _queued(client, first)["project_id"]

    assert _finished_counts(client) == {"done": 1, "failed": 0, "no_summary": 1}

    rig.fail_summary = False
    job = start_job(client, pid, summary_only=True, target_lang="zh-TW")
    wait_status(client, job["id"], "done")
    _queued(client, second)

    assert _finished_counts(client, 2) == {"done": 2, "failed": 0, "no_summary": 0}


class NoTranslation(Summarizing):
    def translate(self, messages: Sequence[Message], temperature: float) -> str:
        raise LlmError("the server went away", retryable=False)


@pytest.mark.parametrize("rig", [NoTranslation()])
def test_a_batch_item_that_failed_before_its_subtitles_offers_none(
    client: Any, tmp_path: Path
) -> None:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"not a real video")

    _queued(client, video)

    assert _item_when(client, "failed")["subtitles_summary"] is None
    assert _finished_counts(client) == {"done": 0, "failed": 1, "no_summary": 0}
