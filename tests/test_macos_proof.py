"""Every step of the runner proof (scripts/mac/prove_bundle.py) fails when the thing it names is
broken. The programs are stand-ins; the real ones are tried on a macOS runner."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from macho_support import mach_o

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "mac"))

import prove_bundle  # noqa: E402

TRANSCRIPT = " ".join(prove_bundle.SPOKEN_WORDS)
ON_METAL = "whisper_backend_init_gpu: using MTL0 backend\n"
ON_CPU = "whisper_backend_init_gpu: no GPU found\n"

Whisper = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


def must_answers(monkeypatch: pytest.MonkeyPatch, said: str) -> None:
    def must(command: list[str], timeout: float = 600) -> str:
        return said

    monkeypatch.setattr(prove_bundle, "must", must)


def answers(stdout: str = TRANSCRIPT, code: int = 0, metal: str = ON_METAL) -> Whisper:
    def whisper(command: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            command, code, stdout, ON_CPU if "-ng" in command else metal
        )

    return whisper


def hangs(command: list[str]) -> subprocess.CompletedProcess[str]:
    raise subprocess.TimeoutExpired(command, 900)


def proof_in(
    tmp_path: Path, kind: type[prove_bundle.Proof] = prove_bundle.Proof
) -> prove_bundle.Proof:
    work = tmp_path / "work"
    (work / "data").mkdir(parents=True)
    (work / "data" / "ggml-large-v3-turbo.bin").write_bytes(b"model")
    report = prove_bundle.Report(tmp_path / "out")
    return kind(report, tmp_path / "App.app", tmp_path / "inputs", work)


def failures_of_whisper_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, whisper: Whisper
) -> int:
    def run(command: list[str], timeout: float = 600) -> subprocess.CompletedProcess[str]:
        return whisper(command)

    proof = proof_in(tmp_path)
    must_answers(monkeypatch, "")
    monkeypatch.setattr(prove_bundle, "run", run)
    proof.report.step("whisper-cli on its own", proof.whisper_directly)
    return proof.report.failed


def test_two_good_whisper_runs_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert failures_of_whisper_alone(tmp_path, monkeypatch, answers()) == 0


@pytest.mark.parametrize(
    "whisper",
    [
        pytest.param(answers(stdout="", code=-11), id="crashes"),
        pytest.param(answers(code=1), id="exits with an error"),
        pytest.param(answers(stdout="[BLANK_AUDIO]"), id="writes other words"),
        pytest.param(hangs, id="never ends"),
    ],
)
def test_each_broken_whisper_run_fails_the_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, whisper: Whisper
) -> None:
    assert failures_of_whisper_alone(tmp_path, monkeypatch, whisper) == 2


def test_a_metal_run_that_fell_back_to_the_processor_fails_the_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert failures_of_whisper_alone(tmp_path, monkeypatch, answers(metal=ON_CPU)) == 1


class JobsApi:
    """The backend as the proof sees it, where a job with the default settings stops at
    `default_stops_at` and one forced onto the processor reaches the translator."""

    def __init__(self, default_stops_at: str) -> None:
        self.default_stops_at = default_stops_at
        self.cpu = False

    def call(self, method: str, path: str, body: Any = None) -> Any:
        if path.endswith("/jobs"):
            self.cpu = body.get("cpu", False)
        return {"id": "p1"}

    def wait(self, path: str, finished: object, timeout: float, key: str = "state") -> Any:
        step = "summarize" if self.cpu else self.default_stops_at
        return {"status": "failed", "step": step, "error": "stopped"}

    def raw(self, method: str, path: str, body: object = None) -> bytes:
        return f"{TRANSCRIPT}\n{''.join(prove_bundle.STAND_IN.values())}".encode()


@pytest.mark.parametrize(("stops_at", "failed"), [("summarize", 0), ("transcribe", 2)])
def test_a_job_with_the_default_settings_that_does_not_reach_the_end_fails_the_proof(
    tmp_path: Path, stops_at: str, failed: int
) -> None:
    proof = proof_in(tmp_path)
    api: Any = JobsApi(stops_at)
    proof.report.step("transcribe and translate", lambda: proof.transcribe_and_translate(api))
    assert proof.report.failed == failed


class RuntimesApi:
    """The backend as the proof sees it, where each runtime it is asked to install lands in the
    data folder with a program that asks for macOS `minos`, unless the download fails."""

    def __init__(self, data: Path, minos: str, state: str = "done") -> None:
        self.data, self.minos, self.state = data, minos, state

    def call(self, method: str, path: str, body: Any = None) -> Any:
        folder = self.data / "runtimes" / path.split("/")[2]
        if self.state == "done":
            folder.mkdir(parents=True)
            (folder / "program").write_bytes(mach_o(self.minos))
        return {"id": "d1"}

    def wait(self, path: str, finished: object, timeout: float, key: str = "state") -> Any:
        return {"state": self.state}


@pytest.mark.parametrize(
    ("minos", "state", "failed"),
    [
        pytest.param("14.0", "done", 0, id="runs on the floor"),
        pytest.param("15.0", "done", 2, id="needs a newer macOS"),
        pytest.param("14.0", "failed", 2, id="does not download"),
    ],
)
def test_a_downloaded_runtime_that_needs_a_newer_macos_fails_the_proof(
    tmp_path: Path, minos: str, state: str, failed: int
) -> None:
    proof = proof_in(tmp_path)
    api: Any = RuntimesApi(tmp_path / "work" / "data", minos, state)

    proof.report.step("downloaded runtimes", lambda: proof.downloaded_runtimes(api))

    assert proof.report.failed == failed


class BurnApi:
    def call(self, method: str, path: str, body: Any = None) -> Any:
        return {"id": "b1", "path": "plain.png", "png_base64": ""}

    def wait(self, path: str, finished: object, timeout: float, key: str = "state") -> Any:
        return {"state": "done", "output": "export.mp4", "error": None}


EXPORTED = "stream|codec_name=h264|width=1280|height=720\nstream|codec_name=aac\n"


@pytest.mark.parametrize(
    ("probed", "changed", "failed"),
    [
        pytest.param(EXPORTED, 50_000, 0, id="good"),
        pytest.param(EXPORTED.replace("h264", "mpeg4"), 50_000, 2, id="not H.264"),
        pytest.param(EXPORTED.replace("stream|codec_name=aac\n", ""), 50_000, 2, id="silent"),
        pytest.param(EXPORTED, 0, 4, id="no subtitle"),
        pytest.param(EXPORTED, 1280 * 240, 4, id="another picture altogether"),
    ],
)
def test_a_broken_export_fails_the_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, probed: str, changed: int, failed: int
) -> None:
    class WithoutPictures(prove_bundle.Proof):
        def first_cue_time(self, api: prove_bundle.Api) -> float:
            return 1.0

        def changed_pixels(self, one: Path, other: Path) -> int:
            return changed

        def libass_log(self, target: str, at: float) -> None:
            pass

    must_answers(monkeypatch, probed)
    proof = proof_in(tmp_path, WithoutPictures)
    api: Any = BurnApi()
    proof.report.step("burned subtitles", lambda: proof.burn(api))
    assert proof.report.failed == failed


@pytest.mark.parametrize(
    ("read", "failed"),
    [
        pytest.param(f"First run\n{prove_bundle.FIRST_RUN_HEADING}\n", 0, id="first-run page"),
        pytest.param("Video Subtitle Translator\nFile\nEdit\n", 1, id="empty window"),
    ],
)
def test_a_window_that_does_not_show_the_first_run_page_fails_the_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, read: str, failed: int
) -> None:
    must_answers(monkeypatch, read)
    proof = proof_in(tmp_path)

    proof.first_run_page(seconds=0)

    assert proof.report.failed == failed


def test_the_heading_the_proof_reads_is_the_one_the_first_run_page_shows() -> None:
    catalog = ROOT / "app" / "src" / "i18n" / "catalog" / "en" / "wizard.ts"

    assert f'"wizard.title": "{prove_bundle.FIRST_RUN_HEADING}"' in catalog.read_text("utf-8")


ARIAL = "fontselect: (Arial, 400, 0) -> /System/Library/Fonts/Supplemental/Arial.ttf, -1, ArialMT"
HEITI = (
    "fontselect: (Arial, 400, 0) -> /System/Library/Fonts/STHeiti Light.ttc, -1, STHeitiTC-Light"
)


ARIAL_BOLD = ARIAL.replace("ArialMT", "Arial-BoldMT")
ARIAL_UNICODE = (
    "fontselect: (Arial, 400, 0) -> /System/Library/Fonts/Supplemental/Arial Unicode.ttf, -1, "
    "ArialUnicodeMS"
)


@pytest.mark.parametrize(
    ("lines", "failed"),
    [
        ([ARIAL], 0),
        ([ARIAL, ARIAL_BOLD], 0),
        ([ARIAL, HEITI], 1),
        ([ARIAL, ARIAL_UNICODE], 1),
        ([], 2),
    ],
)
def test_a_subtitle_that_needed_a_second_font_fails_the_arial_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lines: list[str], failed: int
) -> None:
    said = "".join(f"[Parsed_ass_0 @ 0x1] {line}\n" for line in lines)

    def run(
        command: list[str], timeout: float = 600, **_: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, "", said)

    monkeypatch.setattr(prove_bundle, "run", run)
    report = prove_bundle.Report(tmp_path / "out")

    prove_bundle.libass_draws(report, "ffmpeg", [], "script", tmp_path / "f", "vi", only_arial=True)

    assert report.failed == failed
