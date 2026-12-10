"""The programs `tauri build` would download to pack the Linux AppImage are fixed to a release and
a SHA-256, and the build fails when the bundler downloaded or kept anything else
(scripts/linux/pin_bundler_tools.py, installer/linux-bundler-tools.json)."""

from __future__ import annotations

import hashlib
import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "linux" / "pin_bundler_tools.py"
MUTABLE = re.compile(r"/(continuous|latest|master|main|nightly)(/|$)")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pin_bundler_tools", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


pins_module = _load()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _toy(tmp_path: Path) -> tuple[dict[str, Any], Path]:
    """Pins whose files are small stand-ins, and a tool folder that holds them."""
    contents = {
        "AppRun-x86_64": b"apprun",
        "linuxdeploy-1-x86_64.AppImage": b"\x7fELF....AI\x02rest of linuxdeploy",
        "plugin.AppImage": b"\x7fELF....AI\x02rest of the plugin",
        "runtime-x86_64": b"\x7fELF runtime",
    }
    files = [
        {
            "name": name,
            "url": f"https://example.org/{name}",
            "sha256": _sha(data),
            "size": len(data),
        }
        for name, data in contents.items()
        if name != "runtime-x86_64"
    ]
    runtime = {
        "name": "runtime-x86_64",
        "url": "https://example.org/runtime-x86_64",
        "sha256": _sha(contents["runtime-x86_64"]),
        "size": len(contents["runtime-x86_64"]),
    }
    pins = {"files": files, "runtime": runtime, "written_by_the_bundler": ["gtk.sh"]}
    tools = tmp_path / "cache" / "tauri"
    tools.mkdir(parents=True)
    for name, data in contents.items():
        (tools / name).write_bytes(data)
    (tools / "gtk.sh").write_text("#!/bin/sh\n")
    return pins, tools


def test_every_pinned_tool_names_a_release_and_a_checksum() -> None:
    pins = pins_module.load_pins()
    entries = pins_module.pinned(pins)
    assert {entry["name"] for entry in entries} == {
        "AppRun-x86_64",
        "linuxdeploy-07333c6-x86_64.AppImage",
        "linuxdeploy-plugin-appimage.AppImage",
        "runtime-x86_64",
    }
    for entry in entries:
        assert entry["url"].startswith("https://github.com/"), entry["url"]
        assert not MUTABLE.search(entry["url"]), f"{entry['url']} names a branch that moves"
        assert re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
        assert entry["size"] > 0


def test_the_pinned_linuxdeploy_is_the_one_the_bundler_asks_for() -> None:
    """The bundler skips a download only for the file name it expects, so a pin that drifts from
    its commit hash would be ignored and the bundler would fetch the unchecked one."""
    pins = pins_module.load_pins()
    names = {entry["name"]: entry for entry in pins["files"]}
    linuxdeploy = names["linuxdeploy-07333c6-x86_64.AppImage"]
    assert "/linuxdeploy-07333c6/" in linuxdeploy["url"]


def test_a_tool_folder_with_only_the_pinned_files_passes(tmp_path: Path) -> None:
    pins, tools = _toy(tmp_path)
    assert pins_module.check_tools(tools, pins) == []


def test_the_bundler_zeroing_the_linuxdeploy_magic_bytes_is_not_a_change(tmp_path: Path) -> None:
    pins, tools = _toy(tmp_path)
    path = tools / "linuxdeploy-1-x86_64.AppImage"
    data = bytearray(path.read_bytes())
    data[8:11] = b"\0\0\0"
    path.write_bytes(bytes(data))
    assert pins_module.check_tools(tools, pins) == []


def test_a_replaced_file_is_refused(tmp_path: Path) -> None:
    pins, tools = _toy(tmp_path)
    (tools / "plugin.AppImage").write_bytes(b"\x7fELF....AI\x02a different plugin")
    problems = pins_module.check_tools(tools, pins)
    assert len(problems) == 1
    assert "plugin.AppImage is not the pinned file" in problems[0]


def test_a_file_the_bundler_fetched_on_its_own_is_refused(tmp_path: Path) -> None:
    pins, tools = _toy(tmp_path)
    (tools / "linuxdeploy-0abcdef-x86_64.AppImage").write_bytes(b"newer")
    problems = pins_module.check_tools(tools, pins)
    assert problems == [
        "the bundler's tool folder holds linuxdeploy-0abcdef-x86_64.AppImage, which is not pinned"
    ]


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    pins, tools = _toy(tmp_path)
    (tools / "AppRun-x86_64").unlink()
    assert pins_module.check_tools(tools, pins) == [
        "AppRun-x86_64 is gone from the bundler's tool folder"
    ]


@pytest.mark.parametrize(
    "line",
    [
        "    Downloading https://github.com/linuxdeploy/linuxdeploy-plugin-appimage/releases/download/continuous/x.AppImage",
        "Downloading https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64",
    ],
)
def test_a_download_in_the_bundler_log_is_refused(line: str) -> None:
    assert len(pins_module.check_log(f"Compiling app\n{line}\n    Bundling Yimu.AppImage")) == 1


def test_cargo_fetching_crates_is_not_a_bundler_download() -> None:
    log = "  Downloading crates ...\n   Downloaded serde v1.0.0\n    Bundling Yimu_0.3.0_amd64.deb"
    assert pins_module.check_log(log) == []


def test_an_appimage_must_start_with_the_pinned_runtime(tmp_path: Path) -> None:
    pins, _ = _toy(tmp_path)
    good = tmp_path / "good.AppImage"
    good.write_bytes(b"\x7fELF runtime" + b"squashfs payload")
    bad = tmp_path / "bad.AppImage"
    bad.write_bytes(b"\x7fELF another runtime" + b"squashfs payload")
    runtime = b"\x7fELF runtime"
    assert pins_module.check_appimage(good, pins, runtime) == []
    assert len(pins_module.check_appimage(bad, pins, runtime)) == 1


def _elf_runtime() -> bytes:
    """A 64-bit ELF with a `.digest_md5` section of 16 zero bytes, as the type2 runtime has."""
    names = b"\0.shstrtab\0.digest_md5\0"
    digest_at, strings_at = 0x40, 0x50
    table = strings_at + len(names)
    head = bytearray(0x40)
    head[0:5] = b"\x7fELF\x02"
    head[0x28:0x30] = table.to_bytes(8, "little")
    head[0x3A:0x3C] = (64).to_bytes(2, "little")
    head[0x3C:0x3E] = (3).to_bytes(2, "little")
    head[0x3E:0x40] = (1).to_bytes(2, "little")

    def entry(name: int, offset: int, size: int) -> bytes:
        out = bytearray(64)
        out[0:4] = name.to_bytes(4, "little")
        out[0x18:0x20] = offset.to_bytes(8, "little")
        out[0x20:0x28] = size.to_bytes(8, "little")
        return bytes(out)

    sections = bytes(64) + entry(1, strings_at, len(names)) + entry(11, digest_at, 16)
    return bytes(head) + bytes([0] * 16) + bytes(0x50 - 0x50) + names + sections


def test_what_appimagetool_writes_into_the_runtime_is_not_a_difference(tmp_path: Path) -> None:
    runtime = _elf_runtime()
    pins, _ = _toy(tmp_path)
    pins["runtime"].update(sha256=_sha(runtime), size=len(runtime))
    built = bytearray(runtime + b"squashfs payload")
    built[8:11] = b"AI\x02"
    built[0x40:0x50] = bytes(range(1, 17))
    image = tmp_path / "built.AppImage"
    image.write_bytes(bytes(built))
    assert pins_module.check_appimage(image, pins, runtime) == []
    built[0x30] ^= 1
    image.write_bytes(bytes(built))
    assert len(pins_module.check_appimage(image, pins, runtime)) == 1


def test_verify_adds_up_the_three_checks(tmp_path: Path) -> None:
    pins, tools = _toy(tmp_path)
    log = tmp_path / "tauri.log"
    log.write_text("Downloading https://example.org/x\n", encoding="utf-8")
    (tools / "stray").write_bytes(b"x")
    bad = tmp_path / "bad.AppImage"
    bad.write_bytes(b"nothing like a runtime")
    (tools / "runtime-x86_64").write_bytes(b"\x7fELF runtime")
    problems = pins_module.verify(tools.parent, log, [bad], pins)
    assert len(problems) == 3


def test_the_build_script_seeds_before_the_bundler_and_verifies_after_it() -> None:
    script = (ROOT / "scripts" / "linux" / "build_app.sh").read_text(encoding="utf-8")
    seed = script.index('pin_bundler_tools.py" seed')
    build = script.index("npx tauri build")
    verify = script.index('pin_bundler_tools.py" verify')
    assert seed < build < verify
    assert 'XDG_CACHE_HOME="$TOOLS_CACHE"' in script
    assert 'LDAI_RUNTIME_FILE="$TOOLS_CACHE/tauri/runtime-x86_64"' in script
