"""The Python the installer packs is the one installer/python.json pins.

    python installer/check_python.py [<packed backend folder>]

installer/build.ps1 runs it with the interpreter PyInstaller packs from. Without a folder it checks
that interpreter's version and the OpenSSL and SQLite it loads. With the packed folder it also
checks that the Python, OpenSSL and SQLite DLLs in it are byte for byte that interpreter's.
Standard library only.
"""

from __future__ import annotations

import json
import platform
import sqlite3
import ssl
import sys
from pathlib import Path

PIN = Path(__file__).resolve().parent / "python.json"
PACKED_LIBRARIES = ("python3??.dll", "libcrypto-*.dll", "libssl-*.dll", "sqlite3.dll")


def running() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "openssl": ssl.OPENSSL_VERSION.split()[1],
        "sqlite": sqlite3.sqlite_version,
    }


def version_problems(pin: dict[str, str], found: dict[str, str]) -> list[str]:
    return [
        f"{part} is {version}, but installer/python.json pins {pin.get(part)}"
        for part, version in found.items()
        if pin.get(part) != version
    ]


def packed_problems(packed: Path, base: Path) -> list[str]:
    out: list[str] = []
    for pattern in PACKED_LIBRARIES:
        held = sorted(packed.rglob(pattern))
        if not held:
            out.append(f"{packed} holds no {pattern}")
        for library in held:
            sources = [d / library.name for d in (base, base / "DLLs")]
            if not any(s.is_file() and s.read_bytes() == library.read_bytes() for s in sources):
                out.append(f"{library} is not the {library.name} of the Python in {base}")
    return out


def main(argv: list[str]) -> int:
    found = running()
    errors = version_problems(json.loads(PIN.read_text(encoding="utf-8")), found)
    if argv:
        errors += packed_problems(Path(argv[0]), Path(sys.base_prefix))
    for line in errors:
        print(line, file=sys.stderr)
    if errors:
        return 1
    what = "packed" if argv else "build interpreter"
    print(f"{what}: " + ", ".join(f"{part} {version}" for part, version in found.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
