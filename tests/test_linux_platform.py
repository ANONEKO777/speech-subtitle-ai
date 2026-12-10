"""The 64-bit Linux build: its runtimes, its graphics cards, its fonts, its encoder and its power
commands, each checked from Windows with the Linux answer faked."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from backend.core import render
from backend.core.fonts import fonts_for, no_source_font
from backend.core.notices import notices_of
from backend.core.power import PowerAction, system_power
from backend.manager import hardware, profiles, registry, switch
from backend.manager.context import build_context
from backend.manager.hardware import detect
from backend.manager.platforms import LINUX_X64, WIN_X64
from backend.manager.profiles import Device, ProfileId

LINUX = registry.load(platform=LINUX_X64)


def no_smi() -> str | None:
    return None


def amd_card(drm: Path, index: int, vram_bytes: str, vendor: str = "0x1002") -> None:
    device = drm / f"card{index}" / "device"
    device.mkdir(parents=True)
    (device / "vendor").write_text(f"{vendor}\n", encoding="ascii")
    (device / "mem_info_vram_total").write_text(f"{vram_bytes}\n", encoding="ascii")


def test_linux_lists_a_vulkan_and_a_cpu_build_of_each_program() -> None:
    assert set(LINUX.runtimes) == {
        "whispercpp-b5454-linux-vulkan",
        "whispercpp-b5454-linux-cpu",
        "llama.cpp-b12068-linux-vulkan",
        "llama.cpp-b12068-linux-cpu",
        "crispasr-v0.8.49-linux-vulkan",
    }
    assert {r.backend for r in LINUX.runtimes.values()} == {"vulkan", "cpu"}


def test_the_downloaded_linux_runtimes_are_pinned_and_whisper_is_built_with_the_app() -> None:
    for runtime in LINUX.runtimes.values():
        if runtime.id.startswith("whispercpp-"):
            assert not runtime.url and not runtime.sha256 and runtime.build is not None
        else:
            assert runtime.url is not None and runtime.url.startswith("https://github.com/")
            assert runtime.sha256 is not None and len(runtime.sha256) == 64


def test_every_linux_profile_uses_linux_runtimes_on_vulkan_or_the_cpu() -> None:
    linux = profiles.profiles_for(LINUX_X64)

    assert [p.id for p in linux] == [ProfileId.GPU_24GB, ProfileId.GPU_8GB, ProfileId.CPU]
    for profile in linux:
        assert profile.platform == LINUX_X64
        for stage in (profile.asr, profile.asr_fallback, profile.llm):
            if stage is not None:
                assert stage.runtime in LINUX.runtimes
                assert stage.device in (Device.VULKAN, Device.CPU)


def test_a_profile_id_names_the_profile_of_the_platform_it_runs_on() -> None:
    assert profiles.profile_of(ProfileId.GPU_8GB, LINUX_X64).llm.device is Device.VULKAN
    assert profiles.profile_of(ProfileId.GPU_8GB, WIN_X64).llm.device is Device.CUDA


def test_nvidia_smi_is_looked_for_on_path_by_its_linux_name(tmp_path: Path) -> None:
    root = tmp_path / "root" / "System32"
    root.mkdir(parents=True)
    (root / "nvidia-smi.exe").write_bytes(b"")
    on_path = tmp_path / "bin" / "nvidia-smi"
    on_path.parent.mkdir()
    on_path.write_bytes(b"")
    env = {"SystemRoot": str(tmp_path / "root"), "PATH": str(on_path.parent)}

    found = hardware.find_nvidia_smi(env, legacy=root / "nvidia-smi.exe", system="linux")

    assert found == on_path


def test_an_amd_card_is_read_from_sysfs_and_other_cards_are_skipped(tmp_path: Path) -> None:
    amd_card(tmp_path, 0, str(512 * 1024 * 1024), vendor="0x8086")
    amd_card(tmp_path, 1, str(16 * 1024**3))
    (tmp_path / "card1-DP-1").mkdir()
    amd_card(tmp_path, 2, "garbage")

    gpus = hardware.read_amd_gpus(tmp_path)

    assert [(g.index, g.vram_mib) for g in gpus] == [(1, 16384)]


def test_a_linux_pc_with_an_amd_card_gets_a_vulkan_gpu_profile(tmp_path: Path) -> None:
    amd_card(tmp_path, 0, str(8 * 1024**3))

    found = detect(env={}, smi=no_smi, platform=LINUX_X64, drm=tmp_path)
    selection = profiles.select(found, LINUX)

    assert (found.gpu_name, found.vram_mib, found.platform) == ("AMD GPU", 8192, LINUX_X64)
    assert selection.profile.id is ProfileId.GPU_8GB
    assert selection.profile.llm.device is Device.VULKAN


def test_an_nvidia_card_on_linux_also_runs_on_vulkan(tmp_path: Path) -> None:
    def smi() -> str:
        return "0, NVIDIA GeForce RTX 4090, 24564, 570.86.10\n"

    found = detect(env={}, smi=smi, platform=LINUX_X64, drm=tmp_path)
    selection = profiles.select(found, LINUX)

    assert selection.profile.id is ProfileId.GPU_24GB
    assert selection.profile.asr.runtime == "whispercpp-b5454-linux-vulkan"


def test_a_linux_pc_without_a_card_gets_the_linux_cpu_builds(tmp_path: Path) -> None:
    found = detect(env={}, smi=no_smi, platform=LINUX_X64, drm=tmp_path / "missing")
    selection = profiles.select(found, LINUX)

    assert found.gpu_name is None
    assert selection.profile.id is ProfileId.CPU
    assert selection.profile.llm.runtime == "llama.cpp-b12068-linux-cpu"


def test_the_windows_font_names_become_the_noto_fonts_on_linux() -> None:
    assert fonts_for(["Yu Gothic", "Meiryo"], "linux")[0] == "Noto Sans CJK JP"
    assert fonts_for(["Microsoft JhengHei"], "linux")[0] == "Noto Sans CJK TC"
    assert fonts_for(["Yu Gothic"], "win32") == ("Yu Gothic",)
    assert no_source_font(["ja"], "linux").code == "fonts.noJapaneseLinux"
    assert no_source_font(["zh"], "linux").code == "fonts.noChineseLinux"


def openh264_ffmpeg(monkeypatch: pytest.MonkeyPatch, *, probe_code: int) -> list[list[str]]:
    calls: list[list[str]] = []

    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[Any]:
        calls.append(command)
        if "-encoders" in command:
            return subprocess.CompletedProcess(command, 0, stdout=" V....D libopenh264  OpenH264\n")
        return subprocess.CompletedProcess(command, probe_code, stdout=b"", stderr=b"")

    render._video_encoder.cache_clear()  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(render.subprocess, "run", run)
    return calls


def test_linux_burns_with_openh264_after_one_frame_encodes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VST_SIMULATE_NO_H264", raising=False)
    calls = openh264_ffmpeg(monkeypatch, probe_code=0)

    args = render._video_encoder("ffmpeg", "linux")  # pyright: ignore[reportPrivateUsage]

    assert args[:2] == ("-c:v", "libopenh264")
    assert any("-frames:v" in c for c in calls)


def test_linux_without_a_working_openh264_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VST_SIMULATE_NO_H264", raising=False)
    openh264_ffmpeg(monkeypatch, probe_code=1)

    with pytest.raises(render.EncoderMissing) as caught:
        render._video_encoder("ffmpeg", "linux")  # pyright: ignore[reportPrivateUsage]

    assert [n.code for n in notices_of(caught.value)] == ["render.noH264Linux"]
    render._video_encoder.cache_clear()  # pyright: ignore[reportPrivateUsage]


def test_sleep_and_shutdown_on_linux_ask_systemd() -> None:
    ran: list[tuple[str, ...]] = []

    system_power(PowerAction.SLEEP, "linux", lambda c: ran.append(c) or 0)
    system_power(PowerAction.SHUTDOWN, "linux", lambda c: ran.append(c) or 0)

    assert ran == [("systemctl", "suspend"), ("systemctl", "poweroff")]


@pytest.mark.parametrize(
    ("platform", "failed", "code"),
    [
        (LINUX_X64, False, "profile.why.noGpuLinux"),
        (LINUX_X64, True, "profile.why.gpuProbeFailedLinux"),
        (WIN_X64, False, "profile.why.noNvidiaGpu"),
        (WIN_X64, True, "profile.why.gpuProbeFailed"),
    ],
)
def test_only_linux_says_it_looked_for_an_amd_card_too(
    platform: str, failed: bool, code: str
) -> None:
    machine = hardware.Hardware(None, None, None, 65536, 500000, platform, gpu_probe_failed=failed)
    table = registry.load(platform=platform)
    why = profiles.explain(profiles.select(machine, table), table)
    reasons = [n for n in why.notices if n.code.startswith("profile.why.")]
    assert [n.code for n in reasons] == [code]
    assert ("AMD" in reasons[0].message) == (platform == LINUX_X64)


def test_a_switch_to_a_gpu_profile_with_no_readable_card_says_amd_on_linux_only() -> None:
    gpu_8gb = profiles.ALL_PROFILES[ProfileId.GPU_8GB]
    for platform, code in ((LINUX_X64, "switch.noGpuLinux"), (WIN_X64, "switch.noGpu")):
        machine = hardware.Hardware(None, None, None, 65536, 500000, platform)
        context = build_context(Path("unused"), detect_hardware=lambda m=machine: m)
        [said] = switch.warnings_for(context, gpu_8gb)
        assert said.code == code
        assert ("AMD" in said.message) == (platform == LINUX_X64)
