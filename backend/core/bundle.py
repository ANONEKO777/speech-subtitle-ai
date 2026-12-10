"""The programs the packaged Mac and Linux apps carry inside themselves.

The shell names the app's resource folder in `$VST_BUNDLE_DIR` when that folder carries programs,
which the Mac and Linux apps do (`scripts/mac/build_media_tools.py` and
`scripts/linux/build_media_tools.py` make them):

    <bundle>/ffmpeg/                   ffmpeg and ffprobe (the shell also names this folder in
                                       `$VST_FFMPEG_DIR`, where `find_tool` looks first)
    <bundle>/runtimes/<runtime id>/    a program that has no published download for the system

Without the variable (Windows, `tauri dev`, a terminal) nothing is bundled.
"""

from __future__ import annotations

import os
from pathlib import Path

BUNDLE_ENV = "VST_BUNDLE_DIR"


def bundle_dir() -> Path | None:
    value = os.environ.get(BUNDLE_ENV)
    return Path(value) if value else None


def bundled_runtime_program(runtime_id: str, executable: str) -> Path | None:
    """The program of `runtime_id` inside the app, or None when the app does not carry it."""
    root = bundle_dir()
    if root is None:
        return None
    path = root / "runtimes" / runtime_id / executable
    return path if path.is_file() else None


def carries_ffmpeg() -> bool:
    root = bundle_dir()
    return root is not None and (root / "ffmpeg" / "ffmpeg").is_file()


def is_bundled_ffmpeg(ffmpeg: str) -> bool:
    root = bundle_dir()
    return root is not None and Path(ffmpeg).is_relative_to(root / "ffmpeg")
