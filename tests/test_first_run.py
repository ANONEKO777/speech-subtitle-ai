"""What a first run that did not finish leaves behind: the window asks what the active profile
still needs, and one download fetches exactly that."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from download_support import serve
from manage_support import Rig

from backend.manager.profiles import (
    LLAMA_RUNTIME,
    QWEN3_8B,
    QWEN3_ASR,
    VAD_MODEL,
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


@pytest.mark.parametrize(
    "llm",
    [
        {"source": "ollama", "ollama_model": "qwen3:8b"},
        {
            "source": "cloud",
            "cloud_url": "https://llm.test/v1",
            "cloud_model": "m",
            "cloud_consent": True,
            "api_key": "k-123456789",
        },
    ],
    ids=["ollama", "cloud"],
)
def test_a_translation_source_outside_the_app_needs_no_local_llm(
    rig: Rig, llm: dict[str, Any]
) -> None:
    assert rig.client.put("/api/settings", json={"llm": llm}).status_code == 200

    needs = missing_ids(setup(rig))
    download_all(rig)
    rig.wait_jobs()

    assert not needs & {QWEN3_8B, LLAMA_RUNTIME, CUDART}
    assert {WHISPER_TURBO, WHISPER_RUNTIME} <= needs
    assert setup(rig)["missing"] == []
    assert not (rig.data / "models" / QWEN3_8B).exists()
