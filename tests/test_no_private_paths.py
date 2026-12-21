"""No tracked text file holds the home folder of a real account. A document that points at a
folder on the author's machine writes the Windows user name into a public repository, so it names
the folder with a placeholder such as `C:\\Users\\<user>\\`."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME_FOLDER = re.compile(r"(?:[A-Za-z]:[\\/]+Users|/Users)[\\/]+([^\\/\s\"'`<>*{}$%()\[\]]+)")
EXAMPLE_ACCOUNTS = {"me", "x", "someone", "Public", "Default", "Shared"}


def tracked_text() -> list[tuple[str, str]]:
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True
    ).stdout.decode()
    found: list[tuple[str, str]] = []
    for name in filter(None, listed.split("\0")):
        path = ROOT / name
        if path == Path(__file__).resolve() or not path.is_file():
            continue
        try:
            found.append((name, path.read_text(encoding="utf-8")))
        except UnicodeDecodeError:
            continue
    return found


def test_no_tracked_file_names_the_home_folder_of_a_real_account() -> None:
    leaks = [
        f"{name} names the account {account!r}"
        for name, text in tracked_text()
        for account in HOME_FOLDER.findall(text)
        if account not in EXAMPLE_ACCOUNTS
    ]
    assert leaks == []
