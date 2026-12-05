"""Build the FFmpeg, ffprobe and whisper-cli that go inside the Mac app, from pinned sources.

`installer/mac-tools.json` pins every source: a release archive by SHA-256, or a git repository by
commit. Nothing else is fetched. FFmpeg is built without any GPL or nonfree part, with libass for
burned subtitles, and everything outside macOS is linked in statically, so the programs need no
Homebrew library.

Run it on an Apple-silicon Mac (`scripts/mac/build_app.sh` does):

    uv run --no-project --with meson==<pin> --with ninja==<pin> python <this file>

It needs the Xcode command line tools, git, make, cmake and pkg-config. It writes only under
`installer/build`:

    ffmpeg/                    ffmpeg, ffprobe, LICENSES.txt, BUILD.txt   (packed into the app)
    runtimes/<runtime id>/     whisper-cli, LICENSES.txt, BUILD.txt       (packed into the app)
    mac-sources/               the exact sources and this recipe          (published with a release)
    mac-tools/                 downloads and compile folders
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PINS = ROOT / "installer" / "mac-tools.json"
BUILD = ROOT / "installer" / "build"
PRODUCTS = ("ffmpeg", "whisper")
STAMP = "stamp.txt"
_ATTEMPTS = 3


class BuildError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Archive:
    urls: tuple[str, ...]
    sha256: str


@dataclass(frozen=True, slots=True)
class Commit:
    repository: str
    commit: str


@dataclass(frozen=True, slots=True)
class Component:
    name: str
    product: str
    version: str
    license: str
    license_files: tuple[str, ...]
    source: Archive | Commit

    @property
    def origin(self) -> str:
        """Where the source comes from and what pins it, as one line."""
        if isinstance(self.source, Archive):
            return f"{self.source.urls[0]} (SHA-256 {self.source.sha256})"
        return f"{self.source.repository} (commit {self.source.commit})"


@dataclass(frozen=True, slots=True)
class Pins:
    macos_minimum: str
    build_tools: Mapping[str, str]
    whisper_runtime: str
    components: tuple[Component, ...]

    def of(self, product: str) -> tuple[Component, ...]:
        return tuple(c for c in self.components if c.product == product)


def load_pins(path: Path = PINS) -> Pins:
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    components: list[Component] = []
    for item in raw["components"]:
        source: Archive | Commit = (
            Commit(item["git"], item["commit"])
            if "git" in item
            else Archive(tuple(item["urls"]), item["sha256"])
        )
        if item["product"] not in PRODUCTS:
            raise BuildError(f"{item['name']}: unknown product {item['product']!r}")
        components.append(
            Component(
                item["name"],
                item["product"],
                item["version"],
                item["license"],
                tuple(item["license_files"]),
                source,
            )
        )
    return Pins(raw["macos_minimum"], raw["build_tools"], raw["whisper_runtime"], tuple(components))


def product_dir(pins: Pins, product: str, build: Path = BUILD) -> Path:
    """The folder the app bundle takes the product from. whisper-cli sits in a folder named after
    its registry runtime, so a build for another version is never taken for this one."""
    return build / "ffmpeg" if product == "ffmpeg" else build / "runtimes" / pins.whisper_runtime


def stamp_of(pins: Pins, product: str, pins_path: Path = PINS) -> str:
    """Changes whenever a pin or this recipe does, so a finished product is not built again."""
    digest = hashlib.sha256()
    for path in (pins_path, Path(__file__)):
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    digest.update(product.encode())
    return digest.hexdigest()


def run(command: Sequence[str | Path], cwd: Path, env: Mapping[str, str]) -> None:
    shown = " ".join(str(part) for part in command)
    print(f"+ {shown}", flush=True)
    if subprocess.run([str(p) for p in command], cwd=cwd, env=dict(env)).returncode != 0:
        raise BuildError(f"failed in {cwd}: {shown}")


def sha256_of(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def download(component: Component, archive: Archive, folder: Path) -> Path:
    """The archive, with its hash checked. A copy already there with the right hash is kept."""
    target = folder / archive.urls[0].rsplit("/", 1)[-1]
    if target.is_file() and sha256_of(target) == archive.sha256:
        return target
    folder.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    failures: list[str] = []
    for attempt in range(_ATTEMPTS):
        for url in archive.urls:
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "vst-build"})
                with (
                    urllib.request.urlopen(request, timeout=120) as response,
                    part.open("wb") as out,
                ):
                    shutil.copyfileobj(response, out)
            except OSError as exc:
                failures.append(f"{url}: {exc}")
                continue
            actual = sha256_of(part)
            if actual == archive.sha256:
                part.replace(target)
                return target
            failures.append(f"{url}: SHA-256 is {actual}, the pin is {archive.sha256}")
        time.sleep(5 * (attempt + 1))
    part.unlink(missing_ok=True)
    raise BuildError(f"cannot fetch {component.name}:\n" + "\n".join(failures))


def checkout(commit: Commit, folder: Path, env: Mapping[str, str]) -> None:
    """Exactly the pinned commit. git checks that the objects hash to that name."""
    folder.mkdir(parents=True, exist_ok=True)
    run(["git", "init", "--quiet"], folder, env)
    run(["git", "fetch", "--quiet", "--depth", "1", commit.repository, commit.commit], folder, env)
    run(["git", "checkout", "--quiet", "--detach", "FETCH_HEAD"], folder, env)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=folder, env=dict(env), capture_output=True, text=True
    ).stdout.strip()
    if head != commit.commit:
        raise BuildError(f"{commit.repository}: got {head}, the pin is {commit.commit}")


def fetch(component: Component, work: Path, sources: Path, env: Mapping[str, str]) -> Path:
    """The unpacked source of `component`, fresh, and a copy of what it came from in `sources`."""
    tree = work / "src" / component.name
    shutil.rmtree(tree, ignore_errors=True)
    sources.mkdir(parents=True, exist_ok=True)
    if isinstance(component.source, Commit):
        checkout(component.source, tree, env)
        name = f"{component.name}-{component.source.commit}"
        run(
            ["git", "archive", f"--prefix={name}/", "-o", sources / f"{name}.tar.gz", "HEAD"],
            tree,
            env,
        )
        return tree
    archive = download(component, component.source, work / "downloads")
    shutil.copy2(archive, sources / archive.name)
    tree.mkdir(parents=True)
    with tarfile.open(archive) as handle:
        handle.extractall(tree, filter="data")
    inner = [p for p in tree.iterdir() if p.is_dir()]
    if len(inner) != 1:
        raise BuildError(f"{component.name}: the archive holds {len(inner)} top folders")
    return inner[0]


def build_env(pins: Pins, prefix: Path, base: Mapping[str, str]) -> dict[str, str]:
    """The environment of every compile: only the libraries built here are findable, so nothing
    from Homebrew slips into the programs."""
    dropped = ("PKG_CONFIG_PATH", "CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "LIBRARY_PATH",
               "CFLAGS", "CXXFLAGS", "CPPFLAGS", "LDFLAGS")  # fmt: skip
    env = {k: v for k, v in base.items() if k not in dropped}
    env["PKG_CONFIG_LIBDIR"] = str(prefix / "lib" / "pkgconfig")
    env["MACOSX_DEPLOYMENT_TARGET"] = pins.macos_minimum
    return env


@dataclass(frozen=True, slots=True)
class Job:
    pins: Pins
    source: Path
    prefix: Path
    env: Mapping[str, str]
    cpus: int


MESON_NATIVE = "\n".join(("[binaries]", "cmake = 'false'", ""))
"""Meson looks for a library with CMake when pkg-config has none, and CMake finds Homebrew's."""


def _meson(job: Job, *options: str) -> None:
    """A static release build into the prefix. `--auto-features=disabled` turns off every
    "feature" option that is not asked for here (an option of another kind must be set by name),
    and `--wrap-mode=nodownload` stops meson fetching sources."""
    out = job.source / "_build"
    native = job.prefix / "meson-native.ini"
    native.write_text(MESON_NATIVE, encoding="utf-8")
    always = (
        f"--native-file={native}",
        f"--prefix={job.prefix}",
        "--libdir=lib",
        "--buildtype=release",
        "--default-library=static",
        "--wrap-mode=nodownload",
        "--auto-features=disabled",
    )
    run(["meson", "setup", out, *always, *options], job.source, job.env)
    run(["meson", "install", "-C", out], job.source, job.env)


def build_freetype(job: Job) -> None:
    # `harfbuzz` is not a "feature" option, so it has to be named: left alone, FreeType takes
    # whatever HarfBuzz the machine has.
    _meson(job, "-Dharfbuzz=disabled", "-Dzlib=internal", "-Dmmap=enabled")


def build_fribidi(job: Job) -> None:
    _meson(job, "-Ddocs=false", "-Dbin=false", "-Dtests=false")


def build_harfbuzz(job: Job) -> None:
    _meson(job, "-Dfreetype=enabled", "-Draster=disabled", "-Dvector=disabled", "-Dgpu=disabled",
           "-Dsubset=disabled", "-Dutilities=disabled", "-Dtests=disabled")  # fmt: skip


def build_libunibreak(job: Job) -> None:
    run(
        ["./configure", f"--prefix={job.prefix}", "--disable-shared", "--enable-static"],
        job.source,
        job.env,
    )
    run(["make", f"-j{job.cpus}"], job.source, job.env)
    run(["make", "install"], job.source, job.env)


def build_libass(job: Job) -> None:
    _meson(job, "-Dcoretext=enabled", "-Dfontconfig=disabled", "-Dlibunibreak=enabled",
           "-Dasm=enabled", "-Drequire-system-font-provider=true")  # fmt: skip


def build_dav1d(job: Job) -> None:
    _meson(job, "-Denable_tools=false", "-Denable_tests=false")


def ffmpeg_configure_flags(pins: Pins, prefix: Path) -> list[str]:
    """No `--enable-gpl` and no `--enable-nonfree`, ever. `--disable-autodetect` keeps out every
    library that is not named here."""
    minimum = f"-mmacosx-version-min={pins.macos_minimum}"
    return [
        f"--prefix={prefix}",
        "--cc=clang",
        "--cxx=clang++",
        "--pkg-config-flags=--static",
        f"--extra-cflags={minimum} -I{prefix / 'include'}",
        f"--extra-ldflags={minimum} -L{prefix / 'lib'}",
        "--extra-libs=-lc++",
        "--enable-static",
        "--disable-shared",
        "--disable-autodetect",
        "--disable-network",
        "--disable-doc",
        "--disable-debug",
        "--disable-ffplay",
        "--enable-videotoolbox",
        "--enable-audiotoolbox",
        "--enable-zlib",
        "--enable-bzlib",
        "--enable-iconv",
        "--enable-libass",
        "--enable-libfreetype",
        "--enable-libfribidi",
        "--enable-libharfbuzz",
        "--enable-libdav1d",
    ]


def build_ffmpeg(job: Job) -> None:
    component = next(c for c in job.pins.components if c.name == "ffmpeg")
    # A shallow checkout has no tag, so `ffmpeg -version` would print only a commit.
    (job.source / "VERSION").write_text(component.version + "\n", encoding="utf-8")
    try:
        run(["./configure", *ffmpeg_configure_flags(job.pins, job.prefix)], job.source, job.env)
    except BuildError:
        log = job.source / "ffbuild" / "config.log"
        if log.is_file():
            print("\n".join(log.read_text(errors="replace").splitlines()[-80:]), flush=True)
        raise
    run(["make", f"-j{job.cpus}"], job.source, job.env)
    run(["make", "install"], job.source, job.env)


def whisper_cmake_flags(pins: Pins) -> list[str]:
    """Metal with the shaders inside the program, nothing tied to the CPU of the machine that
    builds (`GGML_NATIVE=OFF`), and no Homebrew library. `GGML_BLAS=OFF`: ggml's BLAS part calls
    `cblas_sgemm` of macOS 13.3 without asking, so it would crash on an older macOS 13."""
    return [
        "-DCMAKE_BUILD_TYPE=Release",
        f"-DCMAKE_OSX_DEPLOYMENT_TARGET={pins.macos_minimum}",
        "-DCMAKE_OSX_ARCHITECTURES=arm64",
        "-DCMAKE_IGNORE_PREFIX_PATH=/opt/homebrew;/usr/local",
        "-DBUILD_SHARED_LIBS=OFF",
        "-DGGML_METAL=ON",
        "-DGGML_METAL_EMBED_LIBRARY=ON",
        "-DGGML_BLAS=OFF",
        "-DGGML_NATIVE=OFF",
        "-DGGML_OPENMP=OFF",
        "-DWHISPER_BUILD_TESTS=OFF",
        "-DWHISPER_BUILD_SERVER=OFF",
        "-DWHISPER_BUILD_EXAMPLES=ON",
    ]


def build_whisper(job: Job) -> None:
    out = job.source / "_build"
    run(["cmake", "-S", job.source, "-B", out, *whisper_cmake_flags(job.pins)], job.source, job.env)
    run(
        ["cmake", "--build", out, "--config", "Release", "--target", "whisper-cli",
         "-j", str(job.cpus)],
        job.source,
        job.env,
    )  # fmt: skip
    built = out / "bin" / "whisper-cli"
    (job.prefix / "bin").mkdir(parents=True, exist_ok=True)
    shutil.copy2(built, job.prefix / "bin" / "whisper-cli")


RECIPES: Mapping[str, Callable[[Job], None]] = {
    "freetype": build_freetype,
    "fribidi": build_fribidi,
    "harfbuzz": build_harfbuzz,
    "libunibreak": build_libunibreak,
    "libass": build_libass,
    "dav1d": build_dav1d,
    "ffmpeg": build_ffmpeg,
    "whisper.cpp": build_whisper,
}
PROGRAMS: Mapping[str, tuple[str, ...]] = {
    "ffmpeg": ("ffmpeg", "ffprobe"),
    "whisper": ("whisper-cli",),
}

# Code copied into whisper.cpp's own tree that whisper-cli compiles in. Each file ends with the
# text of its license, which starts at this line.
WHISPER_VENDORED = (
    ("miniaudio", "examples/miniaudio.h", "This software is available as a choice of"),
    ("stb_vorbis", "examples/stb_vorbis.c", "This software is available under 2 licenses"),
)


# Another author's MIT code inside ggml, in whisper.cpp's tree. The files give only the copyright
# line, so the permission notice is taken from whisper.cpp's own MIT license.
ROPE_AUTHORS = "Copyright (c) 2023 Jeffrey Quesnelle and Bowen Peng"
ROPE_FILES = ("ggml/src/ggml-cpu/ops.cpp", "ggml/src/ggml-metal/kernels/rope.metal")


def license_tail(text: str, marker: str) -> str:
    at = text.rfind(marker)
    if at < 0:
        raise BuildError(f"no license text starting {marker!r}")
    return text[at:].replace("*/", "").rstrip()


def _section(title: str, body: str) -> str:
    rule = "=" * 78
    return f"{rule}\n{title}\n{rule}\n{body.strip()}\n"


def rope_section(tree: Path) -> str:
    for file in ROPE_FILES:
        if ROPE_AUTHORS not in (tree / file).read_text(encoding="utf-8", errors="replace"):
            raise BuildError(f"{file} no longer says {ROPE_AUTHORS!r}; read what it says now")
    permission = license_tail((tree / "LICENSE").read_text(encoding="utf-8"), "Permission is")
    return _section(
        "YaRN rope scaling in ggml, compiled into whisper-cli   License: MIT\n"
        f"From https://github.com/jquesnelle/yarn, in {', '.join(ROPE_FILES)}",
        f"{ROPE_AUTHORS}\n\n{permission}",
    )


def license_sections(component: Component, tree: Path) -> list[str]:
    sections = [
        _section(
            f"{component.name} {component.version}   License: {component.license}   ({name})\n"
            f"Source: {component.origin}",
            (tree / name).read_text(encoding="utf-8", errors="replace"),
        )
        for name in component.license_files
    ]
    if component.name == "whisper.cpp":
        sections += [
            _section(
                f"{name}, compiled into whisper-cli   ({file})",
                license_tail((tree / file).read_text(encoding="utf-8", errors="replace"), marker),
            )
            for name, file, marker in WHISPER_VENDORED
        ]
        sections.append(rope_section(tree))
    return sections


def build_record(pins: Pins, product: str, flags: Sequence[str], compiler: str) -> str:
    """What is needed to build the product again from the same sources."""
    lines = [
        f"{product} for macOS (arm64), minimum macOS {pins.macos_minimum}.",
        "Built by scripts/mac/build_media_tools.py from the sources pinned in "
        "installer/mac-tools.json:",
        "",
        *(f"- {c.name} {c.version}, {c.license}: {c.origin}" for c in pins.of(product)),
        "",
        "Options of the last step:",
        *(f"  {flag}" for flag in flags),
        "",
        f"Compiler: {compiler}",
    ]
    return "\n".join(lines) + "\n"


def build_product(pins: Pins, product: str, build: Path, sources: Path) -> None:
    out = product_dir(pins, product, build)
    stamp = out / STAMP
    wanted = stamp_of(pins, product)
    programs = PROGRAMS[product]
    if (
        stamp.is_file()
        and stamp.read_text(encoding="utf-8").strip() == wanted
        and all((out / p).is_file() for p in programs)
        and all(_source_file(sources, c).is_file() for c in pins.of(product))
    ):
        print(f"{product}: already built from these pins", flush=True)
        return
    work = build / "mac-tools" / product
    prefix = work / "prefix"
    shutil.rmtree(out, ignore_errors=True)
    shutil.rmtree(prefix, ignore_errors=True)
    prefix.mkdir(parents=True)
    env = build_env(pins, prefix, os.environ)
    licenses: list[str] = []
    for component in pins.of(product):
        print(f"== {component.name} {component.version}", flush=True)
        started = time.monotonic()
        tree = fetch(component, work, sources, env)
        RECIPES[component.name](Job(pins, tree, prefix, env, os.cpu_count() or 4))
        licenses += license_sections(component, tree)
        print(f"== {component.name} done in {time.monotonic() - started:.0f} s", flush=True)
    out.mkdir(parents=True)
    for program in programs:
        target = out / program
        shutil.copy2(prefix / "bin" / program, target)
        run(["strip", "-x", target], out, env)
        # An Apple-silicon program must carry a signature, and strip changes the file.
        run(["codesign", "--force", "--sign", "-", target], out, env)
        target.chmod(0o755)
    flags = (
        ffmpeg_configure_flags(pins, Path("<prefix>"))
        if product == "ffmpeg"
        else whisper_cmake_flags(pins)
    )
    compiler = subprocess.run(
        ["clang", "--version"], capture_output=True, text=True
    ).stdout.splitlines()[0]
    (out / "BUILD.txt").write_text(build_record(pins, product, flags, compiler), encoding="utf-8")
    (out / "LICENSES.txt").write_text("\n".join(licenses), encoding="utf-8")
    stamp.write_text(wanted + "\n", encoding="utf-8")


def _source_file(sources: Path, component: Component) -> Path:
    if isinstance(component.source, Commit):
        return sources / f"{component.name}-{component.source.commit}.tar.gz"
    return sources / component.source.urls[0].rsplit("/", 1)[-1]


SOURCES_README = """The corresponding source of the FFmpeg, ffprobe and whisper-cli in the Mac app.

Each archive is the pinned source of one part (installer/mac-tools.json names it with its SHA-256
or commit). To build the programs again, or with your own changes to any part: check out the
project this recipe comes from, change the pin or the unpacked source, and run
scripts/mac/build_media_tools.py on an Apple-silicon Mac. build_media_tools.py and mac-tools.json
here are the copies used for these archives.
"""


def write_sources_notes(sources: Path) -> None:
    sources.mkdir(parents=True, exist_ok=True)
    (sources / "README.txt").write_text(SOURCES_README, encoding="utf-8")
    for path in (PINS, Path(__file__)):
        shutil.copy2(path, sources / path.name)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--only", choices=PRODUCTS, help="build one of the two products")
    args = parser.parse_args(argv)
    if sys.platform != "darwin" or platform.machine() != "arm64":
        print("error: this builds for an Apple-silicon Mac and runs only on one", file=sys.stderr)
        return 2
    missing = [
        tool
        for tool in ("git", "make", "cmake", "clang", "pkg-config", "meson", "ninja", "codesign")
        if shutil.which(tool) is None
    ]
    if missing:
        print(
            f"error: not found: {', '.join(missing)}. Run it through scripts/mac/build_app.sh; "
            "cmake and pkg-config come from  brew install cmake pkgconf",
            file=sys.stderr,
        )
        return 2
    pins = load_pins()
    sources = BUILD / "mac-sources"
    try:
        for product in (args.only,) if args.only else PRODUCTS:
            build_product(pins, product, BUILD, sources)
        write_sources_notes(sources)
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
