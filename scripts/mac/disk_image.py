"""Packs the Mac app into its disk image with a laid out Finder window, and checks that image.

    uv run --locked --only-group dmg python scripts/mac/disk_image.py build --app <app> --out <dmg>
    python scripts/mac/disk_image.py check --dmg <dmg>

Tauri's own disk image step lays the window out by driving Finder with AppleScript and leaves that
out when CI=true. This one writes Finder's settings file (.DS_Store) from the numbers below with the
ds-store package, so no program has to drive Finder and every build gets the same window.
"""

from __future__ import annotations

import argparse
import json
import plistlib
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CONF = ROOT / "app" / "src-tauri" / "tauri.conf.json"
VOLUME_ICON = ROOT / "app" / "src-tauri" / "icons" / "icon.icns"

PRODUCT = str(json.loads(CONF.read_text(encoding="utf-8"))["productName"])
APP_NAME = f"{PRODUCT}.app"
# Where each icon's centre sits, in points from the top left of the window's content.
ICONS = {APP_NAME: (180, 170), "Applications": (480, 170)}
WINDOW_BOUNDS = "{{200, 200}, {660, 400}}"
ICON_SIZE, TEXT_SIZE = 128, 16
HIDDEN_BARS = ("ShowStatusBar", "ShowToolbar", "ShowTabView", "ShowPathbar", "ShowSidebar")
# A hosted Mac now and then refuses one hdiutil call while another process still reads the files.
BUSY = "Resource busy"
ATTEMPTS = 4


def write_layout(out: Path) -> None:
    from ds_store import DSStore  # pyright: ignore

    window: dict[str, Any] = dict.fromkeys(HIDDEN_BARS, False)
    window.update(WindowBounds=WINDOW_BOUNDS, ContainerShowSidebar=False)
    window.update(PreviewPaneVisibility=False, SidebarWidth=0)
    view = {
        "viewOptionsVersion": 1,
        "arrangeBy": "none",
        "iconSize": float(ICON_SIZE),
        "textSize": float(TEXT_SIZE),
        "labelOnBottom": True,
        "showIconPreview": True,
        "showItemInfo": False,
        "gridOffsetX": 0.0,
        "gridOffsetY": 0.0,
        "gridSpacing": 100.0,
        "scrollPositionX": 0.0,
        "scrollPositionY": 0.0,
        # 0 is Finder's own background, which follows light and dark mode.
        "backgroundType": 0,
        "backgroundColorRed": 1.0,
        "backgroundColorGreen": 1.0,
        "backgroundColorBlue": 1.0,
    }
    with DSStore.open(str(out), "w+") as store:  # pyright: ignore
        store["."]["vSrn"] = ("long", 1)
        store["."]["bwsp"] = window
        store["."]["icvp"] = view
        store["."]["icvl"] = (b"type", b"icnv")
        for name, position in ICONS.items():
            store[name]["Iloc"] = position


def icon_position(layout: bytes, name: str) -> tuple[int, int] | None:
    """Reads one Iloc record: the name's length and UTF-16 letters, `Iloc`, `blob`, 16, x, y."""
    record = struct.pack(">I", len(name)) + name.encode("utf-16-be")
    record += b"Ilocblob" + struct.pack(">I", 16)
    at = layout.find(record)
    if at < 0:
        return None
    x, y = struct.unpack_from(">II", layout, at + len(record))
    return x, y


def window_settings(layout: bytes) -> dict[str, Any]:
    at = layout.find(b"bwspblob")
    if at < 0:
        return {}
    (length,) = struct.unpack_from(">I", layout, at + 8)
    return plistlib.loads(layout[at + 12 : at + 12 + length])


def layout_problems(layout: bytes) -> list[str]:
    problems = [
        f"{name} is at {icon_position(layout, name)}, not {position}"
        for name, position in ICONS.items()
        if icon_position(layout, name) != position
    ]
    window = window_settings(layout)
    if window.get("WindowBounds") != WINDOW_BOUNDS:
        problems.append(f"the window is {window.get('WindowBounds')}, not {WINDOW_BOUNDS}")
    problems += [f"{bar} is not off" for bar in HIDDEN_BARS if window.get(bar) is not False]
    return problems


def hdiutil(*arguments: str, sleep: Callable[[float], None] = time.sleep) -> None:
    """Runs hdiutil, again only when it says the resource is busy, and at most ATTEMPTS times."""
    for attempt in range(1, ATTEMPTS + 1):
        done = subprocess.run(
            ["hdiutil", *arguments], capture_output=True, text=True, errors="replace", check=False
        )
        if done.returncode == 0:
            return
        said = (done.stderr or done.stdout).strip()
        print(f"hdiutil {arguments[0]}, attempt {attempt}: {said}", file=sys.stderr, flush=True)
        if BUSY not in said or attempt == ATTEMPTS:
            raise RuntimeError(f"hdiutil {arguments[0]} exited {done.returncode}: {said}")
        sleep(10 * attempt)


@contextmanager
def mounted(image: Path, at: Path, *options: str) -> Generator[Path]:
    at.mkdir()
    hdiutil("attach", "-nobrowse", "-noautoopen", *options, "-mountpoint", str(at), str(image))
    try:
        yield at
    finally:
        hdiutil("detach", str(at))


def build(app: Path, out: Path) -> None:
    if app.name != APP_NAME or not app.is_dir():
        raise RuntimeError(f"expected the folder {APP_NAME}, not {app}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as work:
        stage = Path(work) / "stage"
        stage.mkdir()
        # ditto keeps the signature, the modes and the links inside the app as they are.
        subprocess.run(["ditto", str(app), str(stage / app.name)], check=True)
        (stage / "Applications").symlink_to("/Applications")
        write_layout(stage / ".DS_Store")
        if problems := layout_problems((stage / ".DS_Store").read_bytes()):
            raise RuntimeError(f"the layout just written is wrong: {'; '.join(problems)}")
        shutil.copyfile(VOLUME_ICON, stage / ".VolumeIcon.icns")
        writable = Path(work) / "writable.dmg"
        hdiutil("create", "-ov", "-srcfolder", str(stage), "-volname", PRODUCT,
                "-fs", "HFS+", "-format", "UDRW", str(writable))  # fmt: skip
        with mounted(writable, Path(work) / "mount") as volume:
            # Makes Finder use .VolumeIcon.icns. hdiutil create does not carry this flag over from
            # the source folder, so it is set on the volume itself.
            subprocess.run(["SetFile", "-a", "C", str(volume)], check=True)
            shutil.rmtree(volume / ".fseventsd", ignore_errors=True)
        hdiutil("convert", str(writable), "-format", "UDZO", "-imagekey", "zlib-level=9",
                "-ov", "-o", str(out))  # fmt: skip
    print(f"disk image: {out}")


def image_problems(mount: Path) -> list[str]:
    print("in the image:", ", ".join(sorted(path.name for path in mount.iterdir())))
    problems: list[str] = []
    if not (mount / APP_NAME / "Contents" / "MacOS").is_dir():
        problems.append(f"{APP_NAME} is not in the image")
    link = mount / "Applications"
    if not link.is_symlink() or str(link.readlink()) != "/Applications":
        problems.append("Applications is not a link to /Applications")
    if not (mount / ".VolumeIcon.icns").is_file():
        problems.append("the volume has no .VolumeIcon.icns")
    attributes = subprocess.run(
        ["GetFileInfo", "-a", str(mount)], capture_output=True, text=True, check=False
    ).stdout.strip()
    print(f"volume attributes: {attributes}")
    if "C" not in attributes:
        problems.append("the volume is not marked as having its own icon")
    settings = mount / ".DS_Store"
    if not settings.is_file():
        return [*problems, "no .DS_Store: Finder would open a plain window"]
    layout = settings.read_bytes()
    for name in ICONS:
        print(f".DS_Store: {name} at {icon_position(layout, name)}")
    window = window_settings(layout)
    bars = ", ".join(f"{bar}={window.get(bar)}" for bar in HIDDEN_BARS)
    print(f".DS_Store: window {window.get('WindowBounds')}, {bars}")
    return problems + layout_problems(layout)


def check(dmg: Path) -> int:
    with tempfile.TemporaryDirectory() as work:
        with mounted(dmg, Path(work) / "mount", "-readonly") as volume:
            problems = image_problems(volume)
    for problem in problems:
        print(f"FAIL {problem}")
    print(f"{dmg.name}: {len(problems)} problem(s)")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    building = actions.add_parser("build")
    building.add_argument("--app", type=Path, required=True)
    building.add_argument("--out", type=Path, required=True)
    actions.add_parser("check").add_argument("--dmg", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.action == "check":
        return check(args.dmg.resolve())
    build(args.app.resolve(), args.out.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
