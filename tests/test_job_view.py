"""What the window is told about a job it did not start itself, such as after a reload."""

from __future__ import annotations

import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from rerun_support import Studio, studio
from test_api import start_job

from backend.core.jobs import Job
from backend.core.pipeline import RunReport


@contextmanager
def waiting_job(made: Studio, **body: str) -> Generator[str]:
    """A job of the project that waits behind another one, so that nothing of it has run."""
    free = threading.Event()

    def busy(_: Job) -> RunReport:
        free.wait(30)
        raise OSError("only here to hold the one worker")

    made.client.app.state.jobs.start(Job("someone-else"), busy)
    job = start_job(made.client, made.pid, **body)
    try:
        yield job["id"]
    finally:
        made.client.post(f"/api/jobs/{job['id']}/cancel")
        free.set()


def test_a_job_that_waits_already_says_which_languages_it_takes(tmp_path: Path) -> None:
    """Its project still records the languages of before, until the job starts."""
    with studio(tmp_path) as made, waiting_job(made, source_lang="ja", target_lang="en") as job:
        view = made.client.get(f"/api/projects/{made.pid}").json()

        assert (view["active_job"], view["source_lang"]) == (job, "en")
        assert (view["active_job_source"], view["active_job_target"]) == ("ja", "en")


def test_the_library_names_the_video_that_a_job_is_working_on(tmp_path: Path) -> None:
    """So that a window that has reloaded can follow it."""
    with studio(tmp_path) as made:
        assert "running" not in made.client.get("/api/projects").json()
        with waiting_job(made, source_lang="ja", target_lang="en"):
            assert made.client.get("/api/projects").json()["running"] == str(made.video)
        assert made.client.get("/api/projects").json().get("running") is None
