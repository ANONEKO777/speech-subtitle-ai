"""installer/check_python.py: the Python the installer packs is the one installer/python.json
pins."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIN = json.loads((ROOT / "installer" / "python.json").read_text(encoding="utf-8"))

_spec = importlib.util.spec_from_file_location("check_python", ROOT / "installer/check_python.py")
assert _spec and _spec.loader
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)

NAMES = ("python311.dll", "libcrypto-3-x64.dll", "libssl-3-x64.dll", "sqlite3.dll")


def test_another_openssl_is_named_with_the_pinned_one() -> None:
    found = {key: PIN[key] for key in ("python", "openssl", "sqlite")}
    assert check.version_problems(PIN, found) == []
    assert check.version_problems(PIN, {**found, "openssl": "3.0.13"}) == [
        f"openssl is 3.0.13, but installer/python.json pins {PIN['openssl']}"
    ]


def _folders(tmp_path: Path) -> tuple[Path, Path]:
    base, packed = tmp_path / "python", tmp_path / "backend"
    (base / "DLLs").mkdir(parents=True)
    (packed / "_internal").mkdir(parents=True)
    for name in NAMES:
        home = base if name.startswith("python") else base / "DLLs"
        (home / name).write_bytes(name.encode())
        (packed / "_internal" / name).write_bytes(name.encode())
    return base, packed


def test_the_packed_libraries_are_the_pinned_pythons_own(tmp_path: Path) -> None:
    base, packed = _folders(tmp_path)
    assert check.packed_problems(packed, base) == []


def test_a_library_from_somewhere_else_is_refused(tmp_path: Path) -> None:
    base, packed = _folders(tmp_path)
    other = packed / "_internal" / "libcrypto-3-x64.dll"
    other.write_bytes(b"another build")
    assert check.packed_problems(packed, base) == [
        f"{other} is not the libcrypto-3-x64.dll of the Python in {base}"
    ]


def test_a_pack_without_a_library_is_refused(tmp_path: Path) -> None:
    base, packed = _folders(tmp_path)
    (packed / "_internal" / "sqlite3.dll").unlink()
    assert check.packed_problems(packed, base) == [f"{packed} holds no sqlite3.dll"]
