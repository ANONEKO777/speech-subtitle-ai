"""Summary-only for a project whose speech is not the request's default: a Chinese one."""

from __future__ import annotations

import json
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


class SummaryRig(Rig):
    fail_summary = True
    last: JobOptions

    def resolve(self, options: JobOptions, folder: Path) -> tuple[Settings, Ports]:
        self.last = options
        settings, ports = super().resolve(options, folder)
        own = replace(
            settings,
            source_lang=options.source_lang,
            target_lang=options.target_lang,
            keep_script=options.keep_script,
        )
        return own, ports

    def translate(self, messages: Sequence[Message], temperature: float) -> str:
        if self.last.source_lang != "zh":
            return super().translate(messages, temperature)
        asked = json.loads(messages[1]["content"])["translate"]
        lines = [{"id": c["id"], "en": f"Line number {c['id']} is here."} for c in asked]
        return json.dumps({"translations": lines})

    def summarize(self, messages: Sequence[Message], temperature: float) -> str:
        if self.fail_summary:
            raise LlmError("gone", retryable=False)
        return super().summarize(messages, temperature)


@pytest.fixture
def rig() -> SummaryRig:
    return SummaryRig()


@pytest.fixture
def client(tmp_path: Path, rig: SummaryRig) -> Generator[Any]:
    with open_client(create_app(AppConfig(tmp_path / "data", GUARD, rig.resolve))) as c:
        yield c


@pytest.mark.parametrize(
    ("source", "target", "keep", "sent"),
    [
        ("zh", "en", False, True),
        ("zh", "en", False, False),
        ("zh", "en", True, True),
        ("en", "zh-TW", False, False),
    ],
)
def test_summary_only_keeps_the_projects_own_speech(
    client: Any,
    rig: SummaryRig,
    tmp_path: Path,
    source: str,
    target: str,
    keep: bool,
    sent: bool,
) -> None:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x")
    pid = make_project(client, video)
    job = start_job(client, pid, source_lang=source, target_lang=target, keep_script=keep)
    wait_status(client, job["id"], "failed")
    rig.fail_summary = False

    body: dict[str, Any] = {"summary_only": True}
    if sent:
        body["target_lang"] = target
    reply = client.post(f"/api/projects/{pid}/jobs", json=body)

    assert reply.status_code == 202, reply.text
    wait_status(client, reply.json()["id"], "done")
    got = (rig.last.source_lang, rig.last.target_lang, rig.last.keep_script)
    assert got == (source, target, keep)
