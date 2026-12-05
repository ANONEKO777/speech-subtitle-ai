"""A video whose processing never reached a translation is still listed, so a person can go on with
it: the app may have been closed or killed in the middle."""

from __future__ import annotations

from collections.abc import Generator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_api import GUARD, Rig, make_project, open_client, start_job, wait_status

from backend.core.jobs import JobOptions
from backend.core.pipeline import Ports, Settings
from backend.llm.client import LlmError, Message
from backend.main import AppConfig, create_app


class Failing(Rig):
    """Fake engines whose translation fails, run in the languages the request names."""

    fail_translate = True

    def resolve(self, options: JobOptions, folder: Path) -> tuple[Settings, Ports]:
        settings, ports = super().resolve(options, folder)
        asked = replace(settings, source_lang=options.source_lang, target_lang=options.target_lang)
        return asked, ports

    def translate(self, messages: Sequence[Message], temperature: float) -> str:
        if self.fail_translate:
            raise LlmError("the server went away", retryable=False)
        return super().translate(messages, temperature)


@pytest.fixture
def rig() -> Failing:
    return Failing()


@pytest.fixture
def client(tmp_path: Path, rig: Failing) -> Generator[Any]:
    app = create_app(AppConfig(tmp_path / "data", GUARD, rig.resolve))
    with open_client(app) as c:
        yield c


def _video(tmp_path: Path, name: str = "talk.mp4") -> Path:
    path = tmp_path / name
    path.write_bytes(b"not a real video")
    return path


def _stopped_in_translation(client: Any, video: Path, **languages: str) -> str:
    pid = make_project(client, video)
    job = start_job(client, pid, **languages)
    wait_status(client, job["id"], "failed")
    return pid


def _listed(client: Any) -> dict[str, Any]:
    return client.get("/api/projects").json()


def test_a_video_stopped_before_its_translation_was_made_is_listed(
    client: Any, rig: Failing, tmp_path: Path
) -> None:
    video = _video(tmp_path)
    pid = _stopped_in_translation(client, video, source_lang="ja", target_lang="en")

    listed = _listed(client)

    assert listed["projects"] == []
    [item] = listed["unfinished"]
    assert item == {
        "id": pid,
        "video_path": str(video),
        "title": "talk",
        "exists": True,
        "source_lang": "ja",
        "target_lang": "en",
        "step": "translate",
    }


def test_finishing_it_moves_it_to_the_library(client: Any, rig: Failing, tmp_path: Path) -> None:
    pid = _stopped_in_translation(client, _video(tmp_path))
    rig.fail_translate = False

    job = start_job(client, pid)
    wait_status(client, job["id"], "done")

    listed = _listed(client)
    assert [item["id"] for item in listed["projects"]] == [pid]
    assert listed["unfinished"] == []


def test_a_project_nothing_ever_ran_on_is_not_listed(client: Any, tmp_path: Path) -> None:
    make_project(client, _video(tmp_path))

    assert _listed(client)["unfinished"] == []


def test_a_video_that_is_gone_is_listed_as_missing(client: Any, tmp_path: Path) -> None:
    video = _video(tmp_path)
    _stopped_in_translation(client, video)
    video.unlink()

    assert [item["exists"] for item in _listed(client)["unfinished"]] == [False]


def test_a_video_the_batch_still_holds_is_left_to_the_batch(client: Any, tmp_path: Path) -> None:
    video = _video(tmp_path)
    _stopped_in_translation(client, video)
    client.post("/api/queue/pause", json={})

    reply = client.post("/api/queue/items", json={"items": [{"path": str(video)}]})
    assert reply.status_code == 201, reply.text

    assert _listed(client)["unfinished"] == []


def test_the_newest_comes_first(client: Any, tmp_path: Path) -> None:
    first = _stopped_in_translation(client, _video(tmp_path, "b.mp4"))
    second = _stopped_in_translation(client, _video(tmp_path, "a.mp4"))

    assert [item["id"] for item in _listed(client)["unfinished"]] == [second, first]
