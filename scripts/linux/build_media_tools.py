"""Fetch the FFmpeg and build the whisper-cli that go inside the Linux app, from pinned sources.

`installer/linux-tools.json` pins each part: the BtbN linux64 LGPL FFmpeg archive and the Vulkan SDK
archive by SHA-256, whisper.cpp by commit. Nothing else is fetched. The Vulkan SDK gives the build
its Vulkan headers and glslc (Ubuntu 22.04 packages no glslc); none of it is shipped, and the
whisper-cli built with it loads the system's libvulkan.so.1.

Run it on 64-bit Ubuntu 22.04 (`scripts/linux/build_app.sh` does). It needs git, cmake, a C++
compiler and binutils (objdump, readelf). It writes only under `installer/build`:

    ffmpeg/                    ffmpeg, ffprobe, their license texts, BUILD.txt   (packed in the app)
    lib/                       FFmpeg's shared libraries, at $ORIGIN/../lib of the two programs
    runtimes/<runtime id>/     whisper-cli and its ggml libraries, LICENSE, BUILD.txt
    linux-tools/               downloads, the compile folder, and stamp.txt naming what was built

whisper-cli is built once, with every ggml CPU variant and the Vulkan backend as libraries it loads
when it starts. The Vulkan runtime folder has them all; the CPU one is the same without
libggml-vulkan.so, so it runs on a PC with no Vulkan loader. A second run with the same pins and
this same file reuses what the first made.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PINS = ROOT / "installer" / "linux-tools.json"
BUILD = ROOT / "installer" / "build"
WORK = BUILD / "linux-tools"
LICENSES = ROOT / "installer" / "licenses"
WHISPER_VULKAN = "whispercpp-b5454-linux-vulkan"
WHISPER_CPU = "whispercpp-b5454-linux-cpu"
VULKAN_LIBRARY = "libggml-vulkan.so"
STAMP = "stamp.txt"
_ATTEMPTS = 3
_SONAME = re.compile(r"lib[\w+-]+\.so\.\d+")


class BuildError(Exception):
    pass


def run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    print("+ " + " ".join(command), flush=True)
    return subprocess.run(command, check=True, text=True, **kwargs)  # noqa: S603


def sha256(path: Path) -> str:
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def download(url: str, digest: str, dest: Path) -> Path:
    """`url` into `dest`, kept only when its SHA-256 is `digest`."""
    if dest.is_file() and sha256(dest) == digest:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(dest.name + ".part")
    for attempt in range(1, _ATTEMPTS + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "vst-linux-build"})  # noqa: S310
            with urllib.request.urlopen(request, timeout=120) as reply, partial.open("wb") as out:  # noqa: S310
                shutil.copyfileobj(reply, out, 1 << 20)
            break
        except OSError as error:
            if attempt == _ATTEMPTS:
                raise BuildError(f"cannot download {url}: {error}") from error
            time.sleep(5 * attempt)
    got = sha256(partial)
    if got != digest:
        partial.unlink()
        raise BuildError(f"{url} has SHA-256 {got}, not the pinned {digest}")
    partial.replace(dest)
    return dest


def unpack(archive: Path, into: Path) -> Path:
    """The one top folder of `archive`, unpacked into `into` (emptied first)."""
    shutil.rmtree(into, ignore_errors=True)
    into.mkdir(parents=True)
    with tarfile.open(archive) as held:
        held.extractall(into, filter="tar")
    [top] = list(into.iterdir())
    return top


def max_glibc(path: Path) -> tuple[int, ...]:
    """The newest GLIBC symbol version an ELF file needs, () for none."""
    out = run(["objdump", "-T", str(path)], capture_output=True).stdout
    versions = {
        tuple(int(p) for p in v.split(".")) for v in re.findall(r"GLIBC_(\d+(?:\.\d+)+)", out)
    }
    return max(versions, default=())


def is_elf(path: Path) -> bool:
    with path.open("rb") as data:
        return data.read(4) == b"\x7fELF"


def check_glibc(folder: Path, ceiling: str) -> None:
    """Every program and library under `folder` runs on the oldest glibc the app supports."""
    limit = tuple(int(p) for p in ceiling.split("."))
    too_new = [
        f"{path.relative_to(BUILD)} needs GLIBC_{'.'.join(map(str, needed))}"
        for path in sorted(folder.rglob("*"))
        if path.is_file() and not path.is_symlink() and is_elf(path)
        if (needed := max_glibc(path)) > limit
    ]
    if too_new:
        raise BuildError(f"newer than glibc {ceiling}: " + "; ".join(too_new))


def ffmpeg(pin: dict[str, str]) -> None:
    url = f"https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/{pin['tag']}/{pin['file']}"
    archive = download(url, pin["sha256"], WORK / pin["file"])
    top = unpack(archive, WORK / "ffmpeg")
    program = top / "bin" / "ffmpeg"
    configuration = run([str(program), "-hide_banner", "-buildconf"], capture_output=True).stdout
    if "--enable-version3" not in configuration or re.search(
        r"--enable-(gpl|nonfree)\b", configuration
    ):
        raise BuildError(f"{pin['file']} is not the LGPL build: {configuration}")
    if "--disable-libx264" not in configuration or "--enable-libopenh264" not in configuration:
        raise BuildError(f"{pin['file']} is not built with OpenH264 and without x264")
    config_file = WORK / "ffmpeg-configuration.txt"
    config_file.write_text(configuration, encoding="utf-8")
    run(
        [
            sys.executable,
            str(ROOT / "installer" / "fetch_ffmpeg_licenses.py"),
            "--check-linux",
            str(config_file),
        ]
    )

    programs, libraries = BUILD / "ffmpeg", BUILD / "lib"
    for folder in (programs, libraries):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    for name in ("ffmpeg", "ffprobe"):
        shutil.copy2(top / "bin" / name, programs / name)
    # The programs find the libraries by their soname; the development links are left out. Each
    # library is told to look for the others beside it: the build leaves that to the programs'
    # RPATH, and linuxdeploy, which packs the AppImage, follows every library's own dependencies.
    for library in sorted((top / "lib").glob("lib*.so.*")):
        if _SONAME.fullmatch(library.name):
            shutil.copyfile(library.resolve(), libraries / library.name)
            run(["patchelf", "--set-rpath", "$ORIGIN", str(libraries / library.name)])
    shutil.copyfile(top / "LICENSE.txt", programs / "LICENSE-FFmpeg-LGPL-3.0.txt")
    for text in ("FFmpeg-external-libraries.txt", "FFmpeg-external-libraries-linux.txt"):
        shutil.copyfile(LICENSES / text, programs / text)
    (programs / "BUILD.txt").write_text(
        f"FFmpeg from BtbN/FFmpeg-Builds, release {pin['tag']}, file {pin['file']}\n"
        f"(SHA-256 {pin['sha256']}). FFmpeg commit {pin['source_commit']}:\n"
        f"https://github.com/FFmpeg/FFmpeg/tree/{pin['source_commit']}\n"
        "Built with the scripts at https://github.com/BtbN/FFmpeg-Builds at that tag.\n\n"
        f"configuration: {configuration.strip()}\n",
        encoding="utf-8",
    )
    run([str(programs / "ffmpeg"), "-hide_banner", "-version"], capture_output=True)


def whisper(pin: dict[str, str], sdk_pin: dict[str, str]) -> None:
    sdk_archive = download(sdk_pin["url"], sdk_pin["sha256"], WORK / Path(sdk_pin["url"]).name)
    sdk_top = unpack(sdk_archive, WORK / "vulkan-sdk")
    sdk = sdk_top / "x86_64"
    if not (sdk / "bin" / "glslc").is_file():
        raise BuildError(f"the Vulkan SDK {sdk_pin['version']} has no x86_64/bin/glslc")

    source, build = WORK / "whisper.cpp", WORK / "whisper-build"
    shutil.rmtree(source, ignore_errors=True)
    shutil.rmtree(build, ignore_errors=True)
    run(["git", "init", "--quiet", str(source)])
    run(
        [
            "git",
            "-C",
            str(source),
            "fetch",
            "--quiet",
            "--depth",
            "1",
            pin["repository"],
            pin["commit"],
        ]
    )
    run(["git", "-C", str(source), "checkout", "--quiet", "FETCH_HEAD"])
    env = {
        **os.environ,
        "VULKAN_SDK": str(sdk),
        "PATH": f"{sdk / 'bin'}{os.pathsep}{os.environ['PATH']}",
    }
    run(
        [
            "cmake", "-S", str(source), "-B", str(build),
            "-DCMAKE_BUILD_TYPE=Release",
            "-DGGML_VULKAN=ON",
            "-DGGML_NATIVE=OFF",
            "-DGGML_BACKEND_DL=ON",
            "-DGGML_CPU_ALL_VARIANTS=ON",
            "-DGGML_OPENMP=OFF",
            "-DBUILD_SHARED_LIBS=ON",
            "-DWHISPER_BUILD_TESTS=OFF",
            "-DWHISPER_BUILD_EXAMPLES=ON",
            "-DCMAKE_BUILD_WITH_INSTALL_RPATH=ON",
            "-DCMAKE_INSTALL_RPATH=$ORIGIN",
        ],
        env=env,
    )  # fmt: skip
    run(
        [
            "cmake",
            "--build",
            str(build),
            "--config",
            "Release",
            "--target",
            "whisper-cli",
            "-j",
            str(os.cpu_count() or 2),
        ],
        env=env,
    )

    built = build / "bin"
    notice = (ROOT / "installer" / "LICENSE-whisper.cpp.txt").read_text(encoding="utf-8")
    for runtime in (WHISPER_VULKAN, WHISPER_CPU):
        dest = BUILD / "runtimes" / runtime
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True)
        shutil.copy2(built / "whisper-cli", dest / "whisper-cli")
        for library in sorted(built.glob("lib*.so*")):
            # One file per soname (libggml-base.so.0, libwhisper.so.1) and each backend library.
            wanted = (
                _SONAME.fullmatch(library.name)
                or library.name.endswith(".so")
                and not library.is_symlink()
            )
            if not wanted or (runtime == WHISPER_CPU and library.name == VULKAN_LIBRARY):
                continue
            shutil.copyfile(library.resolve(), dest / library.name)
        (dest / "LICENSE").write_text(notice, encoding="utf-8")
        (dest / "BUILD.txt").write_text(
            f"whisper-cli from {pin['repository']} at {pin['tag']} (commit {pin['commit']}),\n"
            "built by scripts/linux/build_media_tools.py with GGML_VULKAN, GGML_BACKEND_DL and\n"
            f"GGML_CPU_ALL_VARIANTS, using the Vulkan SDK {sdk_pin['version']} for its headers\n"
            "and glslc.\n"
            + (
                "This copy has no libggml-vulkan.so, so it uses the CPU alone.\n"
                if runtime == WHISPER_CPU
                else ""
            ),
            encoding="utf-8",
        )
        run([str(dest / "whisper-cli"), "--help"], capture_output=True)


def stamp(pins: dict[str, Any]) -> str:
    recipe = Path(__file__).read_bytes() + json.dumps(pins, sort_keys=True).encode("utf-8")
    for text in ("FFmpeg-external-libraries.txt", "FFmpeg-external-libraries-linux.txt"):
        recipe += (LICENSES / text).read_bytes()
    return hashlib.sha256(recipe).hexdigest()


def built_already(want: str) -> bool:
    marker = WORK / STAMP
    return (
        marker.is_file()
        and marker.read_text(encoding="utf-8").strip() == want
        and (BUILD / "ffmpeg" / "ffmpeg").is_file()
        and (BUILD / "runtimes" / WHISPER_CPU / "whisper-cli").is_file()
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--fresh", action="store_true", help="build again even when the pins are unchanged"
    )
    args = parser.parse_args(argv)
    if sys.platform != "linux" or os.uname().machine != "x86_64":
        print(
            "error: this builds the tools of the 64-bit Linux app, on 64-bit Linux", file=sys.stderr
        )
        return 1
    pins = json.loads(PINS.read_text(encoding="utf-8"))
    want = stamp(pins)
    try:
        if args.fresh or not built_already(want):
            ffmpeg(pins["ffmpeg"])
            whisper(pins["whisper"], pins["vulkan_sdk"])
            (WORK / STAMP).write_text(want + "\n", encoding="utf-8")
        else:
            print("FFmpeg and whisper-cli are built from these pins already")
        for folder in ("ffmpeg", "lib", "runtimes"):
            check_glibc(BUILD / folder, pins["glibc_max"])
    except (BuildError, OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"FFmpeg in {BUILD / 'ffmpeg'}, whisper-cli in {BUILD / 'runtimes'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
