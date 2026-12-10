"""A run that a killed process cut off leaves its step `running` in `project.json`. Nothing works on
it after the restart, so the service takes it back to `pending` with its key, and the window offers
the same way on as for a step that has not run: the summary button, or the unfinished card."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from test_api import GUARD, Rig, make_project, open_client, start_job, wait_status

from backend.core.model import Project, Step, StepState, StepStatus
from backend.core.pipeline import PROJECT_JSON
from backend.core.subtitle_io import parse_project, render_project
from backend.main import AppConfig, create_app


@contextmanager
def serving(data: Path, rig: Rig) -> Generator[Any]:
    """One start of the service on `data`, which ends when the block does."""
    with open_client(create_app(AppConfig(data, GUARD, rig.resolve))) as client:
        yield client


def finished(data: Path, rig: Rig, video: Path) -> str:
    with serving(data, rig) as client:
        pid = make_project(client, video)
        wait_status(client, start_job(client, pid)["id"], "done")
    return pid


def cut_off(data: Path, **left: StepStatus) -> None:
    """`project.json` as a kill leaves it: each step in `left` running or pending, by name."""
    path = next(data.rglob(PROJECT_JSON))
    project = parse_project(path.read_text("utf-8"))
    for name, status in left.items():
        was = project.steps[Step(name)]
        project = project.with_step(Step(name), StepState(status, was.updated_at_ms, None, was.key))
    path.write_text(render_project(project), "utf-8")


def statuses(client: Any, pid: str) -> dict[str, str]:
    steps = client.get(f"/api/projects/{pid}").json()["steps"]
    return {name: step["status"] for name, step in steps.items()}


def test_a_summary_cut_off_by_a_kill_is_pending_after_the_restart_and_can_be_made(
    tmp_path: Path,
) -> None:
    rig, data, video = Rig(), tmp_path / "data", tmp_path / "talk.mp4"
    video.write_bytes(b"not a real video")
    pid = finished(data, rig, video)
    cut_off(data, summarize=StepStatus.RUNNING)
    next(data.rglob("summary.md")).unlink()
    key = parse_project(next(data.rglob(PROJECT_JSON)).read_text("utf-8")).steps[Step.SUMMARIZE].key

    with serving(data, rig) as client:
        assert statuses(client, pid)["summarize"] == "pending"
        assert statuses(client, pid)["translate"] == "done"
        assert client.get(f"/api/projects/{pid}/summary").status_code == 409
        spoken, translated = rig.transcribed, rig.translate_calls

        job = start_job(client, pid, summary_only=True, target_lang="zh-TW")
        wait_status(client, job["id"], "done")

        assert client.get(f"/api/projects/{pid}/summary").status_code == 200
        assert statuses(client, pid)["summarize"] == "done"
        assert (rig.transcribed, rig.translate_calls) == (spoken, translated)
    saved = parse_project(next(data.rglob(PROJECT_JSON)).read_text("utf-8"))
    assert saved.steps[Step.SUMMARIZE].key == key


def test_a_translation_cut_off_by_a_kill_is_listed_as_unfinished_and_runs_on_from_its_step(
    tmp_path: Path,
) -> None:
    rig, data, video = Rig(), tmp_path / "data", tmp_path / "talk.mp4"
    video.write_bytes(b"not a real video")
    pid = finished(data, rig, video)
    cut_off(
        data,
        translate=StepStatus.RUNNING,
        export=StepStatus.PENDING,
        summarize=StepStatus.PENDING,
    )

    with serving(data, rig) as client:
        library = client.get("/api/projects").json()
        assert [p["id"] for p in library["unfinished"]] == [pid]
        assert library["unfinished"][0]["step"] == "translate"
        assert statuses(client, pid)["translate"] == "pending"
        spoken = rig.transcribed

        wait_status(client, start_job(client, pid)["id"], "done")

        assert rig.transcribed == spoken, "recognition is not made again"
        assert set(statuses(client, pid).values()) == {"done"}
        assert client.get("/api/projects").json()["unfinished"] == []


def test_a_step_that_failed_or_finished_is_left_as_it_is(tmp_path: Path) -> None:
    rig, data, video = Rig(), tmp_path / "data", tmp_path / "talk.mp4"
    video.write_bytes(b"not a real video")
    pid = finished(data, rig, video)
    path = next(data.rglob(PROJECT_JSON))
    before = path.read_text("utf-8")

    with serving(data, rig) as client:
        assert statuses(client, pid)["summarize"] == "done"
    assert path.read_text("utf-8") == before


def test_a_step_of_another_language_is_taken_back_too() -> None:
    running = StepState(StepStatus.RUNNING, 5, None, "k")
    done = StepState(StepStatus.DONE, 6, None, "j")
    project = Project(
        "talk.mp4",
        steps={Step.TRANSLATE: done, Step.EXPORT: done, Step.SUMMARIZE: done},
        parked={"en": {Step.TRANSLATE: done, Step.EXPORT: done, Step.SUMMARIZE: running}},
    )

    idle = project.without_running()

    assert idle.parked["en"][Step.SUMMARIZE] == StepState(StepStatus.PENDING, 5, None, "k")
    assert idle.steps == project.steps
    assert idle.without_running() == idle
