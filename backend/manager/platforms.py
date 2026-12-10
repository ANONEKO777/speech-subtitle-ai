"""Which machine the backend runs on, as data the registry and the profiles can name.

Three platforms are supported: Windows on x64 (`win-x64`), a Mac with Apple silicon
(`macos-arm64`) and Linux on x86_64 (`linux-x64`). Everything else, an Intel Mac or Linux on ARM
for example, gets one plain sentence from `UnsupportedPlatform` and no stack trace."""

from __future__ import annotations

import platform as _platform
import sys

from backend.core.notices import UNSUPPORTED_PLATFORM, noticed

WIN_X64 = "win-x64"
MACOS_ARM64 = "macos-arm64"
LINUX_X64 = "linux-x64"
SUPPORTED = (WIN_X64, MACOS_ARM64, LINUX_X64)


class UnsupportedPlatform(RuntimeError):
    """The machine is none of the supported ones. The text is shown as it is."""


def detect_platform(system: str | None = None, machine: str | None = None) -> str:
    """`win-x64` on any Windows, `macos-arm64` on an Apple-silicon Mac, `linux-x64` on Linux on
    x86_64. `system` is a value of `sys.platform` and `machine` one of `platform.machine()`; both
    default to this machine."""
    system = sys.platform if system is None else system
    machine = _platform.machine() if machine is None else machine
    if system == "win32":
        return WIN_X64
    if system == "darwin" and machine.lower() == "arm64":
        return MACOS_ARM64
    if system.startswith("linux") and machine.lower() in ("x86_64", "amd64"):
        return LINUX_X64
    name = {"darwin": "macOS", "linux": "Linux"}.get(system, system)
    raise noticed(UnsupportedPlatform, UNSUPPORTED_PLATFORM(system=name, machine=machine or "?"))


def check_platform() -> UnsupportedPlatform | None:
    """None on a supported machine, else the error whose sentence to print before exiting."""
    try:
        detect_platform()
    except UnsupportedPlatform as exc:
        return exc
    return None
