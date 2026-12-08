"""On a Mac the language of a video is named by the Metal build of whisper.cpp with the GPU on.
The program itself is not run here: only a Mac can say that it answers, and how fast."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from backend.core import audio, process_guard, vad
from backend.engines.table import engine_paths
from backend.engines.whispercpp import ENGINE_ID
from backend.manager import registry as registry_module
from backend.manager.context import ManagerContext, build_context
from backend.manager.detect import Undetectable, real_detector
from backend.manager.hardware import Hardware
from backend.manager.platforms import MACOS_ARM64
from backend.manager.profiles import VAD_MODEL
from backend.manager.secrets import UnavailableSecretStore

MAC = registry_module.load(platform=MACOS_ARM64)


class Whisper:
    """Stands in for the program: names Japanese for each wav it is given."""

    returncode = 0

    def __init__(self, command: list[str]) -> None:
        self.command = command

    def communicate(self, timeout: float | None = None) -> tuple[bytes, bytes]:
        line = "whisper_full_with_state: auto-detected language: ja (p = 0.990000)\n"
        return b"", (line * self.command.count("-f")).encode()


@pytest.fixture
def commands(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """The command lines the speech program is started with, on the runtimes of a Mac."""
    started: list[list[str]] = []

    def start(command: list[str], **_: Any) -> Whisper:
        started.append(list(command))
        return Whisper(started[-1])

    def adopt(proc: object) -> None:
        pass

    def length(video: Path) -> float:
        return 600.0

    def cut(video: Path, starts: Sequence[float], seconds: float, work: Path) -> list[Path]:
        wavs = [work / f"{index}.wav" for index in range(len(starts))]
        for wav in wavs:
            wav.write_bytes(b"x")
        return wavs

    def speech(wavs: Sequence[Path], model: Path) -> list[float]:
        return [4.0] * len(wavs)

    # Only the choice of runtime is faked: the work folder and its lock stay this machine's own.
    monkeypatch.setattr("backend.manager.profiles.detect_platform", lambda: MACOS_ARM64)
    monkeypatch.setattr(audio, "probe_duration_s", length)
    monkeypatch.setattr(audio, "cut_clips", cut)
    monkeypatch.setattr(vad, "speech_seconds", speech)
    monkeypatch.setattr(subprocess, "Popen", start)
    monkeypatch.setattr(process_guard, "adopt", adopt)
    return started


def mac_with(data: Path, memory_mib: int) -> ManagerContext:
    hardware = Hardware(None, None, None, memory_mib, 500_000, MACOS_ARM64, "Apple M3 Pro")
    return build_context(
        data, MAC, detect_hardware=lambda: hardware, secrets=UnavailableSecretStore()
    )


def test_the_installed_metal_whisper_names_the_language_with_the_gpu_on(
    tmp_path: Path, commands: list[list[str]]
) -> None:
    context = mac_with(tmp_path / "data", 36 * 1024)
    found = engine_paths(ENGINE_ID, context.storage, registry=context.registry)
    vad_model = context.storage.model_file(context.registry.models[VAD_MODEL])
    for path in (found.binary, found.model, vad_model):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")

    heard = real_detector(context, tmp_path / "data")(tmp_path / "talk.mp4")

    assert (heard.code, heard.sure) == ("ja", True)
    assert "macos-metal" in str(found.binary)
    assert commands
    for command in commands:
        assert command[0] == str(found.binary)
        assert "-dl" in command
        assert "-ng" not in command


def test_a_mac_too_small_for_its_gpu_says_so_and_is_not_asked(
    tmp_path: Path, commands: list[list[str]]
) -> None:
    context = mac_with(tmp_path / "data", 4 * 1024)

    with pytest.raises(Undetectable, match="CPU"):
        real_detector(context, tmp_path / "data")(tmp_path / "talk.mp4")
    assert commands == []
