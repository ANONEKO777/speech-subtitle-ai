"""One slow or failed answer of `nvidia-smi` must not quietly turn a GPU machine into a CPU one."""

from __future__ import annotations

import sys
from collections.abc import Generator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_api import AUTH, GUARD, Rig, events, open_client, start_job, wait_status
from test_hardware import RTX_4090, fake_smi

from backend import main as app_main
from backend.core import notices
from backend.core.jobs import JobOptions
from backend.core.pipeline import Ports, Settings
from backend.main import AppConfig, create_app, default_resolver
from backend.manager import hardware, profiles, registry, switch
from backend.manager.active import Compute, compute_for
from backend.manager.context import build_context
from backend.manager.hardware import Hardware, detect
from backend.manager.profiles import Cause, ProfileId

REGISTRY = registry.load()
GPU = Hardware("NVIDIA GeForce RTX 4090", 24564, "596.36", 65536, 500000)
UNCHECKED = Hardware(None, None, None, 65536, 500000, gpu_probe_failed=True)

windows = pytest.mark.skipif(sys.platform != "win32", reason="the fake nvidia-smi is a .cmd file")


def _counting_smi(directory: Path, *answers: str) -> tuple[dict[str, str], Path]:
    """A fake nvidia-smi whose nth run does `answers[n]` (the last one from then on): `ok` prints
    a card, anything else is the exit code."""
    calls = directory / "calls.txt"
    lines = [
        f'echo x>>"{calls}"',
        "set N=0",
        f'for /f "usebackq" %%a in ("{calls}") do set /a N+=1',
    ]
    for number, answer in enumerate(answers, 1):
        compare = "GEQ" if number == len(answers) else "EQU"
        done = f"echo {RTX_4090.strip()}& exit /b 0" if answer == "ok" else f"exit /b {answer}"
        lines.append(f"if %N% {compare} {number} ({done})")
    exe = fake_smi(directory, *lines)
    return {hardware.NVIDIA_SMI_ENV: str(exe)}, calls


def _runs(calls: Path) -> int:
    return len(calls.read_text().split())


@windows
def test_one_failed_answer_is_asked_again(tmp_path: Path) -> None:
    env, calls = _counting_smi(tmp_path, "9", "ok")

    found = detect(env=env)

    assert found.gpu_name == "NVIDIA GeForce RTX 4090"
    assert not found.gpu_probe_failed
    assert _runs(calls) == 2


@windows
def test_a_card_seen_before_is_kept_when_the_check_fails_later(tmp_path: Path) -> None:
    env, calls = _counting_smi(tmp_path, "ok", "9")
    assert detect(env=env).vram_mib == 24564

    again = detect(env=env)

    assert again.vram_mib == 24564
    assert not again.gpu_probe_failed
    assert _runs(calls) == 3, "one good run, then a failed one and its retry"


@windows
def test_a_check_that_never_answered_is_said_not_taken_for_no_card(tmp_path: Path) -> None:
    env, calls = _counting_smi(tmp_path, "9")

    found = detect(env=env)

    assert found.gpu_name is None
    assert found.gpu_probe_failed
    assert _runs(calls) == 2, "retried once and no more"
    selection = profiles.select(found, REGISTRY)
    assert selection.profile.id is ProfileId.CPU
    assert selection.reason is Cause.GPU_PROBE_FAILED
    assert "could not be checked" in profiles.describe(selection, REGISTRY)
    assert "No NVIDIA GPU" not in profiles.describe(selection, REGISTRY)


@windows
def test_no_devices_found_is_an_answer(tmp_path: Path) -> None:
    exe = fake_smi(tmp_path, "echo No devices were found", "exit /b 6")

    found = detect(env={hardware.NVIDIA_SMI_ENV: str(exe)})

    assert found.gpu_name is None
    assert not found.gpu_probe_failed


def test_a_machine_without_nvidia_smi_has_nothing_to_check(tmp_path: Path) -> None:
    found = detect(env={hardware.NVIDIA_SMI_ENV: str(tmp_path / "missing.exe")})

    assert not found.gpu_probe_failed
    assert profiles.select(found, REGISTRY).reason is Cause.NO_NVIDIA_GPU


@pytest.mark.parametrize("path", ["/api/profile", "/api/hardware", "/api/inventory"])
def test_a_request_checks_the_hardware_once(tmp_path: Path, path: str) -> None:
    seen: list[int] = []

    def counted() -> Hardware:
        seen.append(1)
        return GPU

    context = build_context(tmp_path / "data", detect_hardware=counted)
    app = create_app(AppConfig(tmp_path / "data", GUARD, Rig().resolve, manager=context))
    with open_client(app) as client:
        assert client.get(path, headers=AUTH).status_code == 200
        assert len(seen) == 1
        assert client.get(path, headers=AUTH).status_code == 200
        assert len(seen) == 2, "the next request asks again"


def test_a_switch_to_a_gpu_profile_does_not_claim_there_is_no_card(tmp_path: Path) -> None:
    context = build_context(tmp_path / "data", detect_hardware=lambda: UNCHECKED)

    [said] = switch.warnings_for(context, profiles.ALL_PROFILES[ProfileId.GPU_8GB])

    assert said.code == "switch.gpuUnchecked"


def test_only_an_automatic_cpu_choice_counts_as_the_failed_check(tmp_path: Path) -> None:
    assert compute_for(tmp_path, lambda: UNCHECKED).unchecked_gpu
    assert not compute_for(tmp_path, lambda: Hardware(None, None, None, 1, 1)).unchecked_gpu
    assert not compute_for(tmp_path, lambda: GPU).unchecked_gpu
    (tmp_path / "settings.json").write_text('{"schema_version": 1, "profile": "cpu"}', "utf-8")
    chosen = compute_for(tmp_path, lambda: UNCHECKED)
    assert chosen.cpu and not chosen.unchecked_gpu


@pytest.mark.parametrize(("asked_cpu", "warned"), [(False, True), (True, False)])
def test_a_job_that_falls_to_the_cpu_for_that_reason_carries_the_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, asked_cpu: bool, warned: bool
) -> None:
    from backend.manager import resolve

    requests: list[resolve.Request] = []
    rig = Rig()

    def resolved(request: resolve.Request, _folder: Path) -> tuple[Settings, Ports]:
        requests.append(request)
        return rig.resolve(JobOptions("fake", "fake", None, False, (), False, 20), tmp_path)

    def computed(user_data: Path) -> Compute:
        return compute_for(user_data, lambda: UNCHECKED)

    monkeypatch.setattr(resolve, "resolve", resolved)
    monkeypatch.setattr(app_main, "compute_for", computed)
    options = JobOptions("whispercpp", "qwen3-8b-q4_k_m", None, asked_cpu, (), False, 20)

    _, ports = default_resolver(tmp_path)(options, tmp_path)

    assert requests[0].cpu
    assert [n.code for n in ports.warnings] == (["run.gpuUnchecked"] if warned else [])


class Unchecked(Rig):
    def ports(self) -> Ports:
        return replace(super().ports(), warnings=(notices.RUN_GPU_UNCHECKED(),))


@pytest.fixture
def unchecked() -> Unchecked:
    return Unchecked()


@pytest.fixture
def client(tmp_path: Path, unchecked: Unchecked) -> Generator[Any]:
    app = create_app(AppConfig(tmp_path / "data", GUARD, unchecked.resolve))
    with open_client(app) as c:
        yield c


def _video(tmp_path: Path) -> Path:
    path = tmp_path / "talk.mp4"
    path.write_bytes(b"not a real video")
    return path


def test_the_window_hears_the_warning_of_a_job(client: Any, tmp_path: Path) -> None:
    made = client.post("/api/projects", json={"video_path": str(_video(tmp_path))}).json()

    job = start_job(client, made["id"])
    wait_status(client, job["id"], "done")

    assert [n["code"] for n in job["warnings_notices"]] == ["run.gpuUnchecked"]
    first, data = events(client, job["id"])[0]
    assert first == "status"
    assert data["warnings"] == [data["warnings_notices"][0]["message"]]


def test_the_batch_hears_it_while_the_item_runs(
    client: Any, unchecked: Unchecked, tmp_path: Path
) -> None:
    unchecked.hold = True
    client.post("/api/queue/items", json={"items": [{"path": str(_video(tmp_path))}]})
    assert unchecked.in_asr.wait(10)
    try:
        [item] = client.get("/api/queue").json()["items"]
        assert [n["code"] for n in item["warnings_notices"]] == ["run.gpuUnchecked"]
    finally:
        unchecked.hold = False


def test_a_job_with_nothing_to_warn_about_sends_what_it_sent_before(tmp_path: Path) -> None:
    rig = Rig()
    app = create_app(AppConfig(tmp_path / "data", GUARD, rig.resolve))
    with open_client(app) as client:
        made = client.post("/api/projects", json={"video_path": str(_video(tmp_path))}).json()
        job = start_job(client, made["id"])
        wait_status(client, job["id"], "done")

        assert "warnings" not in job
        assert events(client, job["id"])[0] == ("status", {"seq": 0, "status": "queued"})
