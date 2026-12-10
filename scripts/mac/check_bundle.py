"""Check the programs the Mac app carries, on a Mac.

    python3 scripts/mac/check_bundle.py --resources installer/build
    python3 scripts/mac/check_bundle.py --app "<path to Yimu.app>"

`--resources` is a folder holding `ffmpeg/` and `runtimes/` (the build folder, or the Resources
folder of the app). `--app` checks that folder inside the app and the app itself. No Mach-O file in
what is checked, programs and libraries alike, may ask for a newer macOS than the app declares.
Each problem is one line; the exit code is the number of problems, at most 1.
"""

from __future__ import annotations

import argparse
import re
import stat
import struct
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_media_tools import PROGRAMS, Pins, load_pins, product_dir  # noqa: E402

SYSTEM_PREFIXES = ("/usr/lib/", "/System/Library/")
THIN_64 = b"\xcf\xfa\xed\xfe"
UNIVERSAL = {b"\xca\xfe\xba\xbe": ">IIIII", b"\xca\xfe\xba\xbf": ">IIQQII"}
"""The first bytes of a universal file, and the form of its entry for each processor."""
MACH_O_STARTS = frozenset({THIN_64, b"\xce\xfa\xed\xfe", *UNIVERSAL})
CPU_ARM64 = 0x0100000C
LC_VERSION_MIN_MACOSX = 0x24
LC_BUILD_VERSION = 0x32
FORBIDDEN_FLAGS = ("--enable-gpl", "--enable-nonfree", "--enable-libx264", "--enable-libx265")
APP_FILES = (
    "backend/vst-backend",
    "THIRD_PARTY.md",
    "THIRD-PARTY-NOTICES.md",
    "LICENSE",
    "licenses/LICENSE-whisper.cpp.txt",
    "licenses/LICENSES-backend-libraries.txt",
)
APP_FORBIDDEN = ("cudart", "cublas", "nvrtc", ".gguf", "ggml-large", "ffmpeg.exe")
# The weak imports each program may have. On a macOS that lacks such a symbol dyld leaves it empty,
# so a program that uses it without asking the version first crashes there, whatever minimum it
# declares. Add a name only after reading that the code asks first.
WEAK_IMPORTS: Mapping[str, frozenset[str]] = {
    "whisper-cli": frozenset(
        {
            # ggml-metal-device.m makes it only inside `@available(macOS 15.0, ...)`.
            "_OBJC_CLASS_$_MTLResidencySetDescriptor",
            # The compiler's own code behind `@available` imports these two.
            "__availability_version_check",
            "_dispatch_once_f",
        }
    ),
}


def foreign_libraries(otool_l: str) -> list[str]:
    """Libraries from `otool -L` output that a Mac does not come with."""
    names = [line.split(" (")[0].strip() for line in otool_l.splitlines()[1:] if line.strip()]
    return [name for name in names if not name.startswith(SYSTEM_PREFIXES)]


def _arm64_part(data: bytes) -> int | None:
    """Where the Apple-silicon Mach-O header of `data` starts, if it holds one."""
    entry = UNIVERSAL.get(data[:4])
    if entry is None:
        starts = [0]
    else:
        count = struct.unpack_from(">I", data, 4)[0]
        parts = (struct.unpack_from(entry, data, 8 + i * struct.calcsize(entry))
                 for i in range(count))  # fmt: skip
        starts = [part[2] for part in parts if part[0] == CPU_ARM64]
    for start in starts:
        if data[start : start + 4] == THIN_64:
            if struct.unpack_from("<I", data, start + 4)[0] == CPU_ARM64:
                return start
    return None


def minimum_macos(data: bytes) -> str | None:
    """The oldest macOS that the Apple-silicon code of the Mach-O file `data` says it runs on. None
    when it holds no such code or does not say."""
    try:
        start = _arm64_part(data)
        if start is None:
            return None
        at = start + 32
        for _ in range(struct.unpack_from("<I", data, start + 16)[0]):
            command, size = struct.unpack_from("<II", data, at)
            if command in (LC_BUILD_VERSION, LC_VERSION_MIN_MACOSX):
                where = at + (12 if command == LC_BUILD_VERSION else 8)
                packed = struct.unpack_from("<I", data, where)[0]
                version = f"{packed >> 16}.{packed >> 8 & 255}"
                return f"{version}.{packed & 255}" if packed & 255 else version
            at += size
    except struct.error:
        return None
    return None


def mach_o_files(root: Path) -> Iterator[Path]:
    """Every program and library under `root`, whatever its name. A link is left out: what it
    points to inside the app is found under its own name."""
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as handle:
                if handle.read(4) in MACH_O_STARTS:
                    yield path


def check_minimums(
    roots: Sequence[Path], floor: str, say: Callable[[str], object] = print
) -> list[str]:
    """What is wrong with the oldest macOS that the Mach-O files under `roots` ask for, when the
    app says it runs on `floor`. `say` is told what they ask for."""
    problems: list[str] = []
    for root in roots:
        found = {path: minimum_macos(path.read_bytes()) for path in mach_o_files(root)}
        if not found:
            problems.append(f"found no Mach-O file under {root}")
            continue
        for path, minimum in found.items():
            name = path.relative_to(root).as_posix()
            if minimum is None:
                problems.append(f"cannot read which macOS {name} needs on Apple silicon")
            elif newer_than(minimum, floor):
                problems.append(f"{name} needs macOS {minimum}, the app says {floor}")
        asked = Counter(minimum for minimum in found.values() if minimum)
        counts = ", ".join(f"{asked[m]} ask for {m}" for m in sorted(asked, key=version_key))
        say(f"{len(found)} Mach-O files under {root}: {counts}")
    return problems


def weak_imports(symbols: str) -> list[str] | None:
    """The names a program imports weakly, from `nm -m -u`. None when that lists no import at all,
    which no program on a Mac does."""
    found = re.findall(r"\(undefined[^)]*\) (weak )?external (\S+)", symbols)
    return sorted(name for weak, name in found if weak) if found else None


def forbidden_flags(build_configuration: str) -> list[str]:
    words = build_configuration.split()
    return [flag for flag in FORBIDDEN_FLAGS if flag in words]


def version_key(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def newer_than(version: str, limit: str) -> bool:
    return version_key(version) > version_key(limit)


def output_of(*command: str | Path) -> str:
    proc = subprocess.run(
        [str(part) for part in command], capture_output=True, text=True, errors="replace"
    )
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(map(str, command))} exited {proc.returncode}: "
                           f"{(proc.stderr or proc.stdout)[-600:]}")  # fmt: skip
    return proc.stdout + proc.stderr


def check_program(path: Path) -> list[str]:
    if not path.is_file():
        return [f"missing: {path}"]
    problems: list[str] = []
    if not path.stat().st_mode & stat.S_IXUSR:
        problems.append(f"not executable: {path}")
    try:
        if foreign := foreign_libraries(output_of("otool", "-L", path)):
            problems.append(f"{path.name} needs libraries a Mac does not have: {foreign}")
        weak = weak_imports(output_of("nm", "-m", "-u", path))
        if weak is None:
            problems.append(f"cannot read the imports of {path.name}")
        elif unasked := sorted(set(weak) - WEAK_IMPORTS.get(path.name, frozenset())):
            problems.append(
                f"{path.name} imports {unasked} weakly: a macOS without them leaves them empty. "
                "Build it without that use, or read that the code asks the version first and add "
                "the name to WEAK_IMPORTS"
            )
        output_of("codesign", "--verify", "--strict", path)
        archs = output_of("lipo", "-archs", path).split()
        if archs != ["arm64"]:
            problems.append(f"{path.name} is built for {archs}")
    except RuntimeError as exc:
        problems.append(str(exc))
    return problems


def check_ffmpeg(folder: Path) -> list[str]:
    ffmpeg = folder / "ffmpeg"
    problems: list[str] = []
    try:
        configuration = output_of(ffmpeg, "-hide_banner", "-buildconf")
        if bad := forbidden_flags(configuration):
            problems.append(f"ffmpeg was configured with {bad}")
        licence = output_of(ffmpeg, "-hide_banner", "-L")
        if "GNU Lesser General Public" not in licence:
            problems.append(f"ffmpeg does not report the LGPL: {licence[:300]}")
        listed = {
            "-filters": (" ass ", " subtitles ", " scale "),
            "-encoders": (" h264_videotoolbox ", " png ", " mjpeg ", " aac ", " pcm_s16le "),
            "-decoders": (" libdav1d ", " h264 ", " hevc ", " vp9 ", " opus ", " mp3 "),
        }
        for option, wanted in listed.items():
            text = output_of(ffmpeg, "-hide_banner", option)
            problems += [f"ffmpeg {option} lacks {name.strip()}" for name in wanted
                         if name not in text]  # fmt: skip
        output_of(folder / "ffprobe", "-hide_banner", "-version")
    except RuntimeError as exc:
        problems.append(str(exc))
    return problems


def check_resources(resources: Path, pins: Pins, whole: Path | None = None) -> list[str]:
    """The programs in `resources`. The oldest macOS is read from every Mach-O file under `whole`,
    or else under the folder of each program."""
    folders = [product_dir(pins, product, resources) for product in PROGRAMS]
    problems = check_minimums([whole] if whole else folders, pins.macos_minimum)
    for product, programs in PROGRAMS.items():
        folder = product_dir(pins, product, resources)
        for program in programs:
            problems += check_program(folder / program)
        for name in ("LICENSES.txt", "BUILD.txt"):
            if not (folder / name).is_file():
                problems.append(f"missing: {folder / name}")
        if (folder / "LICENSES.txt").is_file():
            text = (folder / "LICENSES.txt").read_text(encoding="utf-8")
            problems += [
                f"{folder / 'LICENSES.txt'} has no text for {c.name} {c.version}"
                for c in pins.of(product)
                if f"{c.name} {c.version}   License: {c.license}" not in text
            ]
    ffmpeg = product_dir(pins, "ffmpeg", resources)
    if (ffmpeg / "ffmpeg").is_file():
        problems += check_ffmpeg(ffmpeg)
    whisper = product_dir(pins, "whisper", resources) / "whisper-cli"
    if whisper.is_file():
        try:
            output_of(whisper, "--help")
        except RuntimeError as exc:
            problems.append(str(exc))
    return problems


def unnamed_libraries(resources: Path) -> list[str]:
    """The libraries PyInstaller packed beside the backend that the app's notices do not name."""
    packed = sorted(p.name for p in (resources / "backend" / "_internal").glob("*.dylib"))
    notices = resources / "THIRD_PARTY.md"
    said = notices.read_text(encoding="utf-8") if notices.is_file() else ""
    return [name for name in packed if name not in said]


GCC_RUNTIME_PREFIXES = ("libgfortran", "libquadmath")


def gcc_runtime_libraries(app: Path) -> list[Path]:
    """The GCC runtime libraries inside the app. NumPy's wheel for macOS 14 uses Accelerate and has
    none; its macOS 11 wheel brings libgfortran and libquadmath (LGPL, no runtime exception), whose
    source the Mac sources zip would then have to hold, as the Linux zip does."""
    return sorted(
        p for p in app.rglob("*") if p.name.startswith(GCC_RUNTIME_PREFIXES) and not p.is_dir()
    )


def check_app(app: Path, pins: Pins) -> list[str]:
    resources = app / "Contents" / "Resources"
    problems = [f"missing: {resources / name}" for name in APP_FILES
                if not (resources / name).is_file()]  # fmt: skip
    problems += [
        f"must not be in the app: {path}"
        for path in app.rglob("*")
        if any(bad in path.name.lower() for bad in APP_FORBIDDEN)
    ]
    problems += [
        f"a GCC runtime library is in the app without its source in the sources zip: {path}"
        for path in gcc_runtime_libraries(app)
    ]
    notices = resources / "THIRD_PARTY.md"
    if notices.is_file() and "Mac app" not in notices.read_text(encoding="utf-8").split("\n")[0]:
        problems.append("THIRD_PARTY.md in the app is not the Mac one")
    if unnamed := unnamed_libraries(resources):
        problems.append(f"THIRD_PARTY.md does not name these libraries of the backend: {unnamed}")
    try:
        output_of("codesign", "--verify", "--deep", "--strict", "--verbose=2", app)
    except RuntimeError as exc:
        problems.append(str(exc))
    return problems + check_resources(resources, pins, whole=app)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--resources", type=Path)
    group.add_argument("--app", type=Path)
    args = parser.parse_args(argv)
    pins = load_pins()
    if args.app:
        problems = check_app(args.app.resolve(), pins)
    else:
        problems = check_resources(args.resources.resolve(), pins)
    for problem in problems:
        print(f"PROBLEM: {problem}")
    print(f"{len(problems)} problem(s)")
    return min(1, len(problems))


if __name__ == "__main__":
    sys.exit(main())
