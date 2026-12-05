"""GET /api/work holds an update install only while the work runs: a self-test or download that
fails or is cancelled stops holding it, and work still queued holds it."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from manage_support import Rig

from backend.manager.profiles import WHISPER_TURBO


def _work(rig: Rig) -> list[str]:
    reply = rig.client.get("/api/work")
    assert reply.status_code == 200, reply.text
    return reply.json()["work"]


def test_a_self_test_that_crashes_stops_holding(rig: Rig) -> None:
    rig.install_profile("gpu-24gb")
    entered, release = threading.Event(), threading.Event()

    def crash(stage: str, program: Path, model: Path, device: Any, timeout_s: float) -> str:
        entered.set()
        release.wait(10)
        raise RuntimeError("boom")

    rig.probe = crash
    crashed: list[BaseException] = []

    def post() -> None:
        try:
            rig.client.post("/api/runtimes/selftest")
        except RuntimeError as e:
            crashed.append(e)

    runner = threading.Thread(target=post)
    runner.start()
    assert entered.wait(10)
    assert _work(rig) == ["selftest"]
    release.set()
    runner.join(10)
    assert len(crashed) == 1
    assert _work(rig) == []


def test_a_self_test_refused_while_a_job_runs_never_holds(rig: Rig) -> None:
    rig.install_profile("gpu-24gb")
    rig.jobs.running = True
    assert rig.client.post("/api/runtimes/selftest").status_code == 409
    rig.jobs.running = False
    assert _work(rig) == []


def test_a_failed_download_stops_holding(rig: Rig) -> None:
    rig.origin.statuses = [404] * 20
    assert rig.client.post(f"/api/models/{WHISPER_TURBO}/download").status_code == 200
    rig.wait_jobs()
    assert "failed" in [j["state"] for j in rig.client.get("/api/downloads").json()]
    assert _work(rig) == []


def test_a_cancelled_download_stops_holding(rig: Rig) -> None:
    rig.origin.sending.clear()
    job = rig.client.post(f"/api/models/{WHISPER_TURBO}/download").json()
    assert _work(rig) == ["download"]
    rig.client.post(f"/api/downloads/{job['id']}/cancel")
    rig.origin.sending.set()
    deadline = time.monotonic() + 20
    state = ""
    while time.monotonic() < deadline:
        state = rig.client.get(f"/api/downloads/{job['id']}").json()["state"]
        if state in ("done", "failed", "cancelled"):
            break
        time.sleep(0.1)
    assert state in ("done", "failed", "cancelled")
    assert _work(rig) == []


def test_a_download_queued_behind_another_holds(rig: Rig) -> None:
    rig.origin.sending.clear()
    assert rig.client.post("/api/profile/download").status_code == 202
    assert _work(rig) == ["download"]
    rig.origin.sending.set()
    rig.wait_jobs()
    assert _work(rig) == []


def test_a_cancel_ends_a_download_whose_transfer_breaks_off(rig: Rig) -> None:
    # A whole small file arrives in one read and completes the job despite a cancel.
    rig.origin.cut_after, rig.origin.cuts_left = 1000, 1
    rig.origin.sending.clear()
    job = rig.client.post(f"/api/models/{WHISPER_TURBO}/download").json()
    rig.client.post(f"/api/downloads/{job['id']}/cancel")
    rig.origin.sending.set()
    rig.wait_jobs()
    assert rig.client.get(f"/api/downloads/{job['id']}").json()["state"] == "cancelled"
    assert _work(rig) == []
