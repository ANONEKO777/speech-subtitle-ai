"""The app is shown as Yimu (譯幕) since 2026-12-08. What finds a person's data kept its old name.

The shown name is free to change. The identifier, the data folder and the key entropy are not:
they locate the settings, projects, models and saved API key of an existing install, so renaming
them would strand that data.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from backend.manager import secrets, storage

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "app/src-tauri/tauri.conf.json").read_text(encoding="utf-8"))
OLD_NAMES = ("Video Subtitle Translator", "Video-Subtitle-Translator")
# Text that describes the past keeps the old name.
HISTORY = (
    "docs/i18n-notes/",
    "docs/SIGNING.zh-TW.md",
    "tests/test_product_name.py",
)


def test_every_name_shown_before_the_catalog_loads_is_yimu() -> None:
    page = (ROOT / "app/index.html").read_text(encoding="utf-8")

    assert CONFIG["productName"] == "Yimu"
    assert [window["title"] for window in CONFIG["app"]["windows"]] == ["Yimu"]
    assert re.findall(r"<title>(.*)</title>", page) == ["Yimu"]


def test_the_data_of_an_install_made_before_the_rename_is_found_under_the_same_names() -> None:
    folders = (ROOT / "app/src-tauri/src/folders.rs").read_text(encoding="utf-8")
    hooks = (ROOT / "installer/hooks.nsh").read_text(encoding="utf-8")

    assert CONFIG["identifier"] == "app.videosubtitletranslator"
    assert storage.APP_DIR == "video-subtitle-translator"
    assert 'const APP_DIR: &str = "video-subtitle-translator";' in folders
    assert r'"$LOCALAPPDATA\video-subtitle-translator"' in hooks
    assert secrets._ENTROPY == b"video-subtitle-translator/v1"  # pyright: ignore[reportPrivateUsage]


def test_no_current_file_shows_the_old_name() -> None:
    tracked = (
        subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True)
        .stdout.decode("utf-8")
        .split("\0")
    )
    current = [path for path in tracked if path and not path.startswith(HISTORY)]

    stale = [
        path
        for path in current
        if (ROOT / path).is_file()
        and any(name.encode() in (ROOT / path).read_bytes() for name in OLD_NAMES)
    ]

    assert stale == []
