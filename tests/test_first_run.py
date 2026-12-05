"""What a first run that did not finish leaves behind: the window asks what the active profile
still needs, and one download fetches exactly that."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from download_support import serve
from manage_support import Rig, cuda_broken

from backend.manager.active import runs_on_cpu
from backend.manager.profiles import (
    LLAMA_CPU_RUNTIME,
    LLAMA_RUNTIME,
    QWEN3_8B,
    QWEN3_ASR,
    VAD_MODEL,
    WHISPER_CPU_RUNTIME,
    WHISPER_RUNTIME,
    WHISPER_TURBO,
)

ALIGNER = "qwen3-forced-aligner-0.6b-q8_0"
SILERO_GGML = "silero-vad-ggml-v6.2.0"
CRISPASR = "crispasr-v0.8.49-win-cuda"
CUDART = "cudart-llama-b12068-win-cuda12.4"


@pytest.fixture
def rig(tmp_path: Path):
    with serve() as origin:
        yield Rig(tmp_path, origin)


def active_option(rig: Rig) -> dict[str, Any]:
    view = rig.client.get("/api/profile").json()
    return next(p for p in view["profiles"] if p["active"])


def setup(rig: Rig) -> dict[str, Any]:
    return rig.client.get("/api/setup").json()


def missing_ids(reply: dict[str, Any]) -> set[str]:
    return {m["id"] for m in reply["missing"]}


def download_all(rig: Rig) -> list[dict[str, Any]]:
    reply = rig.client.post("/api/profile/download")
    assert reply.status_code == 202
    return reply.json()["jobs"]


def test_a_first_run_cut_off_after_the_early_models_is_not_ready(rig: Rig) -> None:
    for model_id in (QWEN3_8B, QWEN3_ASR, ALIGNER, SILERO_GGML):
        rig.install("models", model_id)

    left = setup(rig)

    assert left["profile"] == "gpu-24gb"
    assert missing_ids(left) == {
        WHISPER_TURBO, VAD_MODEL, WHISPER_RUNTIME, CRISPASR, LLAMA_RUNTIME, CUDART,
    }  # fmt: skip
    assert left["download_bytes"] == sum(m["size_bytes"] for m in left["missing"])


def test_one_download_makes_the_active_profile_ready(rig: Rig) -> None:
    rig.install("models", QWEN3_8B)

    download_all(rig)
    rig.wait_jobs()

    assert setup(rig)["missing"] == []


@pytest.mark.parametrize("already", [(), (ALIGNER,), (ALIGNER, SILERO_GGML)])
def test_the_jobs_add_up_to_what_the_profile_lists_as_missing(
    rig: Rig, already: tuple[str, ...]
) -> None:
    for model_id in already:
        rig.install("models", model_id)
    listed = active_option(rig)["download_bytes"]

    jobs = download_all(rig)

    assert sum(j["bytes_total"] for j in jobs) == listed
    rig.wait_jobs()
    assert setup(rig)["missing"] == []


OLLAMA = {"source": "ollama", "ollama_model": "qwen3:8b"}
CLOUD = {
    "source": "cloud",
    "cloud_url": "https://llm.test/v1",
    "cloud_model": "m",
    "cloud_consent": True,
    "api_key": "k-123456789",
}
OUTSIDE = pytest.mark.parametrize("llm", [OLLAMA, CLOUD], ids=["ollama", "cloud"])


def translate_with(rig: Rig, llm: dict[str, Any]) -> None:
    assert rig.client.put("/api/settings", json={"llm": llm}).status_code == 200


def self_test(rig: Rig) -> dict[str, Any]:
    reply = rig.client.post("/api/runtimes/selftest")
    assert reply.status_code == 200
    return reply.json()


def install_runtime(rig: Rig, runtime_id: str) -> None:
    assert rig.client.post(f"/api/runtimes/{runtime_id}/install").status_code == 200
    rig.wait_jobs()


@OUTSIDE
def test_a_translation_source_outside_the_app_needs_no_local_llm(
    rig: Rig, llm: dict[str, Any]
) -> None:
    translate_with(rig, llm)

    needs = missing_ids(setup(rig))
    download_all(rig)
    rig.wait_jobs()

    assert not needs & {QWEN3_8B, LLAMA_RUNTIME, CUDART}
    assert {WHISPER_TURBO, WHISPER_RUNTIME} <= needs
    assert setup(rig)["missing"] == []
    assert not (rig.data / "models" / QWEN3_8B).exists()


@OUTSIDE
def test_with_translation_outside_the_app_the_self_test_passes_after_one_download(
    rig: Rig, llm: dict[str, Any]
) -> None:
    translate_with(rig, llm)
    download_all(rig)
    rig.wait_jobs()

    report = self_test(rig)

    assert report["ok"], report["message"]
    assert report["device"] == "cuda"
    assert [s["stage"] for s in report["stages"]] == ["asr"]


@OUTSIDE
def test_with_translation_outside_the_app_a_broken_gpu_falls_back_to_the_cpu(
    rig: Rig, llm: dict[str, Any]
) -> None:
    translate_with(rig, llm)
    download_all(rig)
    rig.wait_jobs()
    rig.probe = cuda_broken

    asked = self_test(rig)
    install_runtime(rig, WHISPER_CPU_RUNTIME)
    report = self_test(rig)

    assert not asked["ok"]
    assert WHISPER_CPU_RUNTIME in asked["message"]
    assert LLAMA_CPU_RUNTIME not in asked["message"]
    assert report["ok"], report["message"]
    assert report["device"] == "cpu"
    assert report["fallback"] is not None
    assert runs_on_cpu(rig.data, rig.ctx.detect_hardware, rig.registry)
    assert setup(rig)["on_cpu"] is True
    assert setup(rig)["missing"] == []


def test_back_to_the_built_in_translation_after_a_cpu_fallback_lists_the_cpu_program(
    rig: Rig,
) -> None:
    translate_with(rig, CLOUD)
    download_all(rig)
    rig.wait_jobs()
    install_runtime(rig, WHISPER_CPU_RUNTIME)
    rig.probe = cuda_broken
    assert self_test(rig)["fallback"] is not None

    translate_with(rig, {"source": "builtin"})
    needs = missing_ids(setup(rig))
    download_all(rig)
    rig.wait_jobs()

    assert LLAMA_CPU_RUNTIME in needs
    assert setup(rig)["missing"] == []
    assert self_test(rig)["device"] == "cpu"


@pytest.mark.parametrize(("profile", "on_cpu"), [("cpu", True), ("gpu-24gb", False)])
def test_setup_says_whether_jobs_run_on_the_processor(rig: Rig, profile: str, on_cpu: bool) -> None:
    assert rig.client.put("/api/profile", json={"profile": profile}).status_code == 200

    assert setup(rig)["on_cpu"] is on_cpu
