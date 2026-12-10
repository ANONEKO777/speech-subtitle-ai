"""Keep `tauri build` from fetching unchecked programs while it packs the Linux AppImage.

The bundler downloads AppRun, linuxdeploy and linuxdeploy-plugin-appimage into its tool folder
when they are missing, and the plugin's appimagetool fetches the AppImage runtime, which ends up
at the start of the signed AppImage. Those URLs name a branch or a tag whose files can be
replaced. installer/linux-bundler-tools.json fixes each to a release and a SHA-256.

    seed    downloads the pinned files, checks them, and puts them where the bundler looks first,
            so it downloads nothing
    verify  fails when the bundler's log shows a download, when a file in its tool folder is not
            one of the pinned files, and when an AppImage does not start with the pinned runtime

Both take `--cache`, the folder that holds `tauri/`: build_app.sh sets XDG_CACHE_HOME to it for
`tauri build`, which is where the bundler's cache_dir() points.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PINS = ROOT / "installer" / "linux-bundler-tools.json"
_ATTEMPTS = 3
_MAGIC = slice(8, 11)
_APPIMAGE_TYPE_2 = b"AI\x02"
"""The bundler zeroes these three bytes of linuxdeploy after it prepares it, so that tools which
look for AppImages leave it alone (tauri-bundler's `dd ... seek=8 count=3`)."""
_DOWNLOAD = re.compile(r"Downloading\s+https?://")
"""What tauri-bundler logs before every download. Cargo's "Downloading crates ..." has no URL."""


class PinError(Exception):
    pass


def load_pins(path: Path = PINS) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def pinned(pins: dict[str, Any]) -> list[dict[str, Any]]:
    return [*pins["files"], pins["runtime"]]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def original(name: str, data: bytes) -> bytes:
    """`data` as it was before the bundler zeroed the AppImage magic bytes."""
    if name.endswith(".AppImage") and data[_MAGIC] == b"\0\0\0":
        return data[: _MAGIC.start] + _APPIMAGE_TYPE_2 + data[_MAGIC.stop :]
    return data


def fetch(pin: dict[str, Any]) -> bytes:
    data = b""
    for attempt in range(1, _ATTEMPTS + 1):
        try:
            request = urllib.request.Request(pin["url"], headers={"User-Agent": "vst-linux-build"})  # noqa: S310
            with urllib.request.urlopen(request, timeout=120) as reply:  # noqa: S310
                data = reply.read()
            break
        except OSError as error:
            if attempt == _ATTEMPTS:
                raise PinError(f"cannot download {pin['url']}: {error}") from error
            time.sleep(5 * attempt)
    if digest(data) != pin["sha256"] or len(data) != pin["size"]:
        raise PinError(f"{pin['url']} has SHA-256 {digest(data)}, not the pinned {pin['sha256']}")
    return data


def seed(cache: Path, pins: dict[str, Any]) -> Path:
    """The pinned files in `cache/tauri`, the folder the bundler takes its tools from."""
    tools = cache / "tauri"
    if tools.exists():
        shutil.rmtree(tools)
    tools.mkdir(parents=True)
    for pin in pinned(pins):
        data = fetch(pin)
        target = tools / pin["name"]
        target.write_bytes(data)
        target.chmod(0o755)
        print(f"pinned {pin['name']}  sha256 {pin['sha256']}  {pin['url']}")
    return tools


def check_log(log: str) -> list[str]:
    return [
        f"the bundler downloaded something: {line.strip()}"
        for line in log.splitlines()
        if _DOWNLOAD.search(line)
    ]


def check_tools(tools: Path, pins: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    wanted = {pin["name"]: pin for pin in pinned(pins)}
    allowed = set(wanted) | set(pins["written_by_the_bundler"])
    for name, pin in wanted.items():
        path = tools / name
        if not path.is_file():
            problems.append(f"{name} is gone from the bundler's tool folder")
        elif digest(original(name, path.read_bytes())) != pin["sha256"]:
            problems.append(f"{name} is not the pinned file (SHA-256 {pin['sha256']})")
    problems.extend(
        f"the bundler's tool folder holds {path.name}, which is not pinned"
        for path in sorted(tools.iterdir())
        if path.name not in allowed
    )
    return problems


_EMBEDDED = (b".digest_md5", b".sha256_sig", b".sig_key")
"""The sections of the runtime that appimagetool fills in when it embeds it in an AppImage."""


def _embedded_ranges(runtime: bytes) -> list[tuple[int, int]]:
    """Where appimagetool writes into `runtime` (its MD5 digest, signature and key sections) and the
    magic bytes it sets, found in the section headers of the 64-bit ELF `runtime`."""
    ranges = [(_MAGIC.start, _MAGIC.stop)]
    if runtime[:4] != b"\x7fELF" or runtime[4] != 2:
        return ranges
    table, size, count, names = (
        int.from_bytes(runtime[0x28:0x30], "little"),
        int.from_bytes(runtime[0x3A:0x3C], "little"),
        int.from_bytes(runtime[0x3C:0x3E], "little"),
        int.from_bytes(runtime[0x3E:0x40], "little"),
    )
    if not table or table + size * count > len(runtime) or names >= count:
        return ranges
    header = [runtime[table + i * size : table + (i + 1) * size] for i in range(count)]
    strings = int.from_bytes(header[names][0x18:0x20], "little")
    for entry in header:
        name = runtime[strings + int.from_bytes(entry[0:4], "little") :].split(b"\0", 1)[0]
        if name in _EMBEDDED:
            offset = int.from_bytes(entry[0x18:0x20], "little")
            ranges.append((offset, offset + int.from_bytes(entry[0x20:0x28], "little")))
    return ranges


def _blank(data: bytes, ranges: list[tuple[int, int]]) -> bytes:
    out = bytearray(data)
    for begin, stop in ranges:
        out[begin:stop] = bytes(len(out[begin:stop]))
    return bytes(out)


def check_appimage(appimage: Path, pins: dict[str, Any], runtime: bytes) -> list[str]:
    """The AppImage starts with the pinned `runtime`, apart from the places appimagetool writes."""
    pin = pins["runtime"]
    ranges = _embedded_ranges(runtime)
    with appimage.open("rb") as stream:
        start = stream.read(pin["size"])
    if digest(runtime) == pin["sha256"] and _blank(start, ranges) == _blank(runtime, ranges):
        return []
    return [
        f"{appimage.name} does not start with the pinned AppImage runtime "
        f"({pin['url']}, SHA-256 {pin['sha256']})"
    ]


def verify(cache: Path, log: Path, appimages: list[Path], pins: dict[str, Any]) -> list[str]:
    problems = check_log(log.read_text(encoding="utf-8", errors="replace"))
    problems += check_tools(cache / "tauri", pins)
    runtime = (cache / "tauri" / pins["runtime"]["name"]).read_bytes()
    for appimage in appimages:
        problems += check_appimage(appimage, pins, runtime)
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("seed", "verify"):
        sub = commands.add_parser(name)
        sub.add_argument("--cache", type=Path, required=True)
    verifying = commands.choices["verify"]
    verifying.add_argument("--log", type=Path, required=True)
    verifying.add_argument("--appimage", type=Path, action="append", default=[])
    args = parser.parse_args(argv)
    pins = load_pins()
    try:
        if args.command == "seed":
            seed(args.cache, pins)
            return 0
        problems = verify(args.cache, args.log, args.appimage, pins)
    except (PinError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if problems:
        return 1
    print(
        "the bundler downloaded nothing, its tool folder holds only the pinned files, "
        f"and {len(args.appimage)} AppImage(s) start with the pinned runtime"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
