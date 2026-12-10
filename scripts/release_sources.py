"""Collects the corresponding source of the FFmpeg builds the Windows and Linux apps carry.

    python scripts/release_sources.py btbn --platform windows|linux --out <folder>
    python scripts/release_sources.py ubuntu --appdir <folder> --out <folder>
    python scripts/release_sources.py gcc-runtime --appdir <folder> --out <folder>

Both apps carry FFmpeg as BtbN/FFmpeg-Builds builds it, which links dozens of libraries, and the
Linux app carries system libraries too. A release that ships those programs must ship their
source, so the workflows run this and the release folder gets
`Yimu_<version>_<platform>-sources.zip` (scripts/source_release.py), as the Mac release does.

`btbn` writes, from the pins in installer/source-pins.json:
  FFmpeg/                FFmpeg at the commit the build names
  FFmpeg-Builds/         BtbN's scripts, variants and patches at the commit its autobuild tag has
  whisper.cpp/           whisper.cpp at the commit the app's runtimes are built from
  libraries/<stage>.tar.xz  each library stage that BtbN's scripts enable for the build, fetched
                         with the commands its own `ffbuild_dockerdl` gives, at its fixed commit
`ubuntu` adds ubuntu/, the Ubuntu source packages of the system libraries inside the AppImage,
found with dpkg on the machine that built it and downloaded from Launchpad, each file checked
against the SHA-256 in the package's .dsc.
`gcc-runtime` adds gcc-runtime/, the Red Hat source packages of the two GCC runtime libraries
(libgfortran and libquadmath) that numpy's Linux wheel carries inside the Python backend. It
finds them in the AppDir, checks each file's ELF build id against installer/source-pins.json
(a numpy that carries other builds stops the job until the pins are brought up to date), and
downloads the source package each pin names, checked against its SHA-256.

Every file is listed with its SHA-256 in sources.json. Run it only on a CI runner: it downloads
gigabytes. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / "installer" / "source-pins.json"
MANIFEST = "sources.json"
README = "README.txt"
_LAUNCHPAD = "https://launchpad.net/ubuntu/+archive/primary/+sourcefiles"
_ARCHIVES = ("http://archive.ubuntu.com/ubuntu", "http://security.ubuntu.com/ubuntu")
_PARTS = ("main", "universe", "restricted", "multiverse")
_ATTEMPTS = 3
_ELF = b"\x7fELF"
_GCC_RUNTIME_FILE = re.compile(r"^lib(gfortran|quadmath)[^/]*\.so(\.|$)")
_PT_NOTE = 4
_NT_GNU_BUILD_ID = 3


class SourceError(Exception):
    pass


def load_pins(path: Path = PINS) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_of(path: Path) -> str:
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def run(command: Sequence[str | Path], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    print("+ " + " ".join(str(part) for part in command), flush=True)
    return subprocess.run(command, check=True, text=True, **kwargs)  # noqa: S603


def tar_folder(folder: Path, archive: Path, *, compress: str) -> None:
    """`folder` as a tar that does not depend on the machine's clock, users or file order, without
    git's own folder: the commit it was taken at is in sources.json."""
    archive.parent.mkdir(parents=True, exist_ok=True)
    tar = [
        "tar",
        "--sort=name",
        "--mtime=@0",
        "--owner=0",
        "--group=0",
        "--numeric-owner",
        "--exclude=.git",
        "-C",
        str(folder),
        "-cf",
        "-",
        ".",
    ]
    with archive.open("wb") as out:
        packer = subprocess.Popen([*compress.split()], stdin=subprocess.PIPE, stdout=out)  # noqa: S603
        assert packer.stdin is not None
        maker = subprocess.Popen(tar, stdout=packer.stdin)  # noqa: S603
        packer.stdin.close()
        if maker.wait() != 0 or packer.wait() != 0:
            raise SourceError(f"could not pack {folder} into {archive}")


def git_checkout(repository: str, commit: str, into: Path) -> None:
    """The one commit of `repository`, as BtbN's git-mini-clone fetches it."""
    into.mkdir(parents=True, exist_ok=True)
    run(["git", "init", "-q", str(into)])
    run(["git", "-C", str(into), "remote", "add", "origin", repository])
    for attempt in range(1, _ATTEMPTS + 1):
        try:
            run(["git", "-C", str(into), "fetch", "-q", "--depth=1", "origin", commit])
            break
        except subprocess.CalledProcessError:
            if attempt == _ATTEMPTS:
                raise
    run(["git", "-C", str(into), "-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD"])
    head = run(["git", "-C", str(into), "rev-parse", "HEAD"], capture_output=True).stdout.strip()
    if head != commit:
        raise SourceError(f"{repository} gave {head}, not the pinned {commit}")


def read_manifest(out: Path) -> dict[str, Any]:
    path = out / MANIFEST
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "platform": None,
        "pins": {},
        "stages": {},
        "ubuntu": {},
        "gcc_runtime": {},
        "files": {},
    }


def write_manifest(out: Path, manifest: dict[str, Any]) -> None:
    """Lists every file under `out` but this one and the readme, with its SHA-256."""
    files: dict[str, dict[str, Any]] = {}
    for path in sorted(p for p in out.rglob("*") if p.is_file()):
        name = path.relative_to(out).as_posix()
        if name not in (MANIFEST, README):
            files[name] = {"sha256": sha256_of(path), "size": path.stat().st_size}
    manifest["files"] = files
    (out / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (out / README).write_text(readme(manifest), encoding="utf-8")


def readme(manifest: Mapping[str, Any]) -> str:
    pins = manifest["pins"]
    platform = str(manifest["platform"]).capitalize()
    lines = [
        f"Corresponding source of the {platform} app of Yimu (video-subtitle-translator)",
        "",
        "Yimu itself is free software under the GNU Affero General Public License, version 3 or",
        "later. Its source is at https://github.com/ANONEKO777/speech-subtitle-ai, at the tag of",
        "the release this file came with. This archive holds the source of the other programs",
        f"the {platform} app carries under licenses that ask for it (the LGPL, the GPL with its",
        "exceptions, MPL and others), and some that do not, so that nothing needs to be requested.",
        "",
        "FFmpeg/",
        f"  FFmpeg at commit {pins['ffmpeg']['commit']}, the commit the bundled ffmpeg and ffprobe",
        f"  are built from (the version they print ends in g{pins['ffmpeg']['commit'][:10]}).",
        "FFmpeg-Builds/",
        f"  BtbN/FFmpeg-Builds at commit {pins['btbn']['commit']}",
        f"  (tag {pins['btbn']['tag']}), which built them: the scripts that configure and build",
        "  FFmpeg and every library below, the variants (lgpl-shared) and the patches applied to",
        "  FFmpeg. To build again, follow its README with that target and variant.",
        "libraries/",
        "  One archive for each library the build links, as BtbN's scripts download it at the",
        "  commit they fix, with the Rust crates of librsvg and the dependencies of shaderc, which",
        "  their download steps fetch. Each archive has the name of the script that downloads it.",
        "  Git's own folders are left out; sources.json has the commit of each.",
        "whisper.cpp/",
        f"  whisper.cpp at tag {pins['whisper']['tag']}, commit {pins['whisper']['commit']},",
        "  which the app's speech recognition programs are built from.",
    ]
    if manifest["ubuntu"]:
        lines += [
            "ubuntu/",
            "  The Ubuntu source packages (as .dsc files with the files they list) of the system",
            "  libraries that the AppImage carries, such as WebKitGTK, GTK and GLib, at the",
            "  versions installed on the machine that built it. sources.json says which file",
            "  came from which package.",
        ]
    if manifest.get("gcc_runtime"):
        lines += [
            "gcc-runtime/",
            "  The Red Hat source packages (.src.rpm: the GCC source, Red Hat's patches and",
            "  the spec file) that numpy's Linux wheel took its two GCC runtime libraries",
            "  from. They sit in the Python backend of the app as libgfortran-*.so.5* and",
            "  libquadmath-*.so.0*, in backend/_internal and backend/_internal/numpy.libs,",
            "  and the AppImage's bundler put a third copy of each in usr/lib:",
        ]
        for name, found in manifest["gcc_runtime"]["libraries"].items():
            lines += [
                f"  {name}: GCC {found['gcc']}, {found['license']},",
                f"    build id {found['build_id']}, from {found['source']['name']}.",
            ]
        lines += [
            "  libquadmath has no runtime exception (LGPL-2.1-or-later), so its source",
            "  belongs here. The exception of libgfortran covers programs that use it, not",
            "  the library file, so its source is here too.",
        ]
    lines += [
        "",
        "sources.json lists every file here with its SHA-256 and says how each was found.",
        "",
    ]
    if manifest["platform"] == "linux":
        lines += [
            "Not included: the compiler and the C library that the build used, and the",
            "Python, Node and Rust packages the app itself is built from, which its source",
            "names in its lock files. The GCC runtime libraries that Ubuntu supplies",
            "(libatomic and others) are in ubuntu/ with the rest of their package's source.",
            "",
        ]
    else:
        lines += [
            "Not included: the compiler and the C library that the build used (the GCC",
            "runtime libraries are linked under their runtime exception, and the mingw-w64",
            "runtime and winpthreads under permissive licenses whose notices are in",
            "licenses/LICENSES-backend-libraries.txt), and the Python, Node and Rust",
            "packages the app itself is built from, which its source names in its lock",
            "files. numpy's OpenBLAS library for Windows has libgfortran, the mingw-w64",
            "runtime and winpthreads linked in statically and holds no libquadmath.",
            "",
        ]
    return "\n".join(lines)


def enabled_stages(btbn: Path, target: str, variant: str, addin: str, into: Path) -> list[str]:
    """Writes `<stage>.dl` into `into` for each library stage that BtbN's scripts enable for this
    build, holding the commands its own download step runs, as `generate.sh` and `download.sh` ask
    for them. Returns the stage names."""
    script = r"""
set -e
shopt -s nullglob
cd "$BTBN"
source util/vars.sh "$TARGET" "$VARIANT" "$ADDIN"
for STAGE in scripts.d/*.sh scripts.d/*/*.sh; do
    (
        SELF="$STAGE"
        STAGENAME="$(basename "$STAGE" | sed 's/.sh$//')"
        source util/dl_functions.sh
        source "$STAGE"
        ffbuild_enabled || exit 0
        STG="$(ffbuild_dockerdl)"
        [[ -n "$STG" ]] || exit 0
        printf '%s\n' "$STG" > "$OUT/$STAGENAME.dl"
    )
done
"""
    into.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "BTBN": str(btbn), "TARGET": target, "VARIANT": variant}
    env.update({"ADDIN": addin, "OUT": str(into)})
    run(["bash", "-c", script], env=env)
    return sorted(p.stem for p in into.glob("*.dl"))


def fetch_stage(stage: str, commands: Path, shims: Path, out: Path) -> dict[str, str]:
    """Runs one stage's download commands in an empty folder and packs what they leave."""
    work = Path(tempfile.mkdtemp(prefix=f"stage-{stage}-", dir=commands.parent))
    try:
        env = {**os.environ, "PATH": f"{shims}{os.pathsep}{os.environ['PATH']}"}
        script = (
            f'set -xe -o pipefail; shopt -s dotglob; eval "set -e; $(cat "{commands.as_posix()}")"'
        )
        run(["bash", "-c", script], cwd=work, env=env)
        head = ""
        if (work / ".git").is_dir():
            head = run(
                ["git", "-C", str(work), "rev-parse", "HEAD"], capture_output=True
            ).stdout.strip()
        tar_folder(work, out / "libraries" / f"{stage}.tar.xz", compress="xz -T0 -6")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"commit": head, "download": commands.read_text(encoding="utf-8").strip()}


def shims_for(btbn: Path, into: Path) -> Path:
    """The programs BtbN's image puts on PATH that the download commands call."""
    into.mkdir(parents=True, exist_ok=True)
    for name, script in (
        ("git-mini-clone", "git-mini-clone.sh"),
        ("retry-tool", "retry-tool.sh"),
        ("check-wget", "check-wget.sh"),
    ):
        target = into / name
        shutil.copyfile(btbn / "images" / "base" / script, target)
        target.chmod(0o755)
    # BtbN's image has newer autotools than a runner. What `autoreconf` makes is the build's, not
    # the source's, so a failure of it keeps the downloaded files and says so.
    soft = into / "autoreconf"
    soft.write_text(
        "#!/bin/sh\n"
        'here=$(dirname "$0")\n'
        'PATH=$(printf %s "$PATH" | sed "s|^$here:||")\n'
        'autoreconf "$@" || echo "note: autoreconf failed, the sources stay as downloaded" >&2\n'
        "exit 0\n",
        encoding="utf-8",
    )
    soft.chmod(0o755)
    return into


def collect_btbn(platform: str, out: Path, pins: Mapping[str, Any]) -> None:
    btbn_pin = pins["btbn"]
    target = btbn_pin["targets"][platform]
    manifest = read_manifest(out)
    manifest.update(platform=platform, pins=pins)
    scratch = Path(tempfile.mkdtemp(prefix="vst-sources-"))
    try:
        btbn = scratch / "FFmpeg-Builds"
        git_checkout(btbn_pin["repository"], btbn_pin["commit"], btbn)
        tar_folder(
            btbn,
            out / "FFmpeg-Builds" / f"FFmpeg-Builds-{btbn_pin['commit']}.tar.gz",
            compress="gzip -9n",
        )
        for name, repository, commit in (
            ("FFmpeg", pins["ffmpeg"]["repository"], pins["ffmpeg"]["commit"]),
            ("whisper.cpp", pins["whisper"]["repository"], pins["whisper"]["commit"]),
        ):
            checkout = scratch / name
            git_checkout(repository, commit, checkout)
            tar_folder(checkout, out / name / f"{name}-{commit}.tar.gz", compress="gzip -9n")
            shutil.rmtree(checkout, ignore_errors=True)
        commands = scratch / "dl"
        stages = enabled_stages(btbn, target, btbn_pin["variant"], btbn_pin["addin"], commands)
        if not stages:
            raise SourceError("BtbN's scripts enable no library stage for this build")
        shims = shims_for(btbn, scratch / "shims")
        # One at a time: they share the network and the disk, and a failure then names its stage.
        failed: list[str] = []
        for stage in stages:
            try:
                manifest["stages"][stage] = fetch_stage(stage, commands / f"{stage}.dl", shims, out)
            except (subprocess.CalledProcessError, OSError) as error:
                print(f"stage {stage} FAILED: {error}", flush=True)
                failed.append(stage)
                continue
            print(f"stage {stage} done", flush=True)
        if failed:
            raise SourceError(f"the download steps of {len(failed)} stage(s) failed: {failed}")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    write_manifest(out, manifest)


def is_elf(path: Path) -> bool:
    try:
        with path.open("rb") as data:
            return data.read(4) == _ELF
    except OSError:
        return False


def bundled_system_files(appdir: Path) -> list[Path]:
    """The programs and libraries linuxdeploy copied into the AppDir from the system, not those
    of the app: its own resources are under usr/lib/Yimu and its program is in usr/bin. The
    AppRun at the root of the AppDir is Tauri's."""
    own = (appdir / "usr" / "lib" / "Yimu", appdir / "usr" / "bin")
    return sorted(
        p
        for p in (appdir / "usr").rglob("*")
        if p.is_file()
        and not p.is_symlink()
        and not any(p.is_relative_to(folder) for folder in own)
        and is_elf(p)
    )


def system_paths(appdir: Path, bundled: Path) -> list[str]:
    """Where the machine that built the AppImage held the file, by the folders linuxdeploy copies
    from; the first of these that exists and that dpkg knows is the file's package."""
    rest = bundled.relative_to(appdir / "usr").as_posix()
    rest = rest.removeprefix("lib/")
    names = [
        f"/usr/lib/x86_64-linux-gnu/{rest}",
        f"/lib/x86_64-linux-gnu/{rest}",
        f"/usr/lib/{rest}",
        f"/usr/{bundled.relative_to(appdir / 'usr').as_posix()}",
    ]
    return [n for n in names if os.path.lexists(n)]


def package_of(path: str) -> str | None:
    for candidate in dict.fromkeys([path, os.path.realpath(path)]):
        found = subprocess.run(  # noqa: S603
            ["dpkg-query", "-S", candidate],
            capture_output=True,
            text=True,
            check=False,  # noqa: S607
        )
        if found.returncode == 0 and found.stdout.strip():
            return found.stdout.split(":", 1)[0].split(",")[0].strip().split(":")[0]
    return None


def source_of(package: str) -> tuple[str, str]:
    """The Ubuntu source package and version that `package` was built from, as installed."""
    line = run(
        ["dpkg-query", "-W", "-f=${source:Package} ${source:Version}", package], capture_output=True
    ).stdout.split()
    return line[0], line[1]


def parse_dsc(text: str) -> list[tuple[str, str, int]]:
    """The (name, SHA-256, size) of each file a Debian source control file lists."""
    found: list[tuple[str, str, int]] = []
    listing = False
    for line in text.splitlines():
        if line.startswith("Checksums-Sha256:"):
            listing = True
        elif listing and line.startswith(" "):
            digest, size, name = line.split()
            found.append((name, digest, int(size)))
        elif listing:
            break
    return found


def fetch(url: str) -> bytes:
    last: Exception | None = None
    for _ in range(_ATTEMPTS):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "vst-release-sources"})  # noqa: S310
            with urllib.request.urlopen(request, timeout=300) as reply:  # noqa: S310
                return reply.read()
        except OSError as error:
            last = error
    raise SourceError(f"cannot download {url}: {last}")


def source_bases(source: str, plain: str) -> list[str]:
    """Where a source package's files can be had: Launchpad, which keeps every published version,
    then the Ubuntu archive and its security archive, which keep the current ones."""
    prefix = source[:4] if source.startswith("lib") else source[0]
    pool = [f"{host}/pool/{part}/{prefix}/{source}" for host in _ARCHIVES for part in _PARTS]
    return [f"{_LAUNCHPAD}/{source}/{plain}", *pool]


def fetch_from(bases: list[str], name: str) -> tuple[bytes, str]:
    errors: list[str] = []
    for base in bases:
        try:
            return fetch(f"{base}/{name}"), base
        except SourceError as error:
            errors.append(str(error))
    raise SourceError("; ".join(errors))


def fetch_ubuntu_source(source: str, version: str, out: Path) -> list[dict[str, Any]]:
    plain = version.split(":", 1)[-1]
    folder = out / "ubuntu" / f"{source}_{plain}"
    folder.mkdir(parents=True, exist_ok=True)
    dsc, base = fetch_from(source_bases(source, plain), f"{source}_{plain}.dsc")
    print(f"{source} {plain}: {base}", flush=True)
    (folder / f"{source}_{plain}.dsc").write_bytes(dsc)
    listed = parse_dsc(dsc.decode("utf-8", errors="replace"))
    if not listed:
        raise SourceError(f"{source}_{plain}.dsc lists no SHA-256")
    files: list[dict[str, Any]] = []
    for name, digest, size in listed:
        data, _ = fetch_from([base], name)
        if hashlib.sha256(data).hexdigest() != digest or len(data) != size:
            raise SourceError(f"{name} of {source} {plain} is not the file its .dsc lists")
        (folder / name).write_bytes(data)
        files.append({"name": name, "sha256": digest, "size": size})
    return files


def collect_ubuntu(appdir: Path, out: Path) -> None:
    manifest = read_manifest(out)
    by_package: dict[str, list[str]] = {}
    unmapped: list[str] = []
    for bundled in bundled_system_files(appdir):
        relative = bundled.relative_to(appdir).as_posix()
        package = next((p for p in map(package_of, system_paths(appdir, bundled)) if p), None)
        if package:
            by_package.setdefault(package, []).append(relative)
        else:
            unmapped.append(relative)
    if not by_package:
        raise SourceError(f"no file of {appdir} belongs to an installed package")
    sources: dict[tuple[str, str], list[str]] = {}
    for package in sorted(by_package):
        sources.setdefault(source_of(package), []).append(package)
    with ThreadPoolExecutor(max_workers=4) as pool:
        keys = sorted(sources)

        def one(key: tuple[str, str]) -> list[dict[str, Any]]:
            return fetch_ubuntu_source(key[0], key[1], out)

        fetched = list(pool.map(one, keys))
    manifest["ubuntu"] = {
        "sources": [
            {
                "source": source,
                "version": version,
                "packages": sources[(source, version)],
                "files": files,
            }
            for (source, version), files in zip(keys, fetched, strict=True)
        ],
        "bundled": by_package,
        "not_in_a_package": unmapped,
    }
    manifest.update(platform="linux", pins=load_pins())
    write_manifest(out, manifest)
    print(f"{len(sources)} Ubuntu source packages for {len(by_package)} packages")
    for name in unmapped:
        print(f"warning: {name} belongs to no installed package", file=sys.stderr)


def build_id(path: Path) -> str | None:
    """The GNU build id of a 64-bit little-endian ELF file, from its PT_NOTE segments, which stay
    when a file is stripped and when its soname or RPATH is rewritten."""
    try:
        data = path.read_bytes()
        if data[:4] != _ELF or data[4] != 2 or data[5] != 1:
            return None
        phoff = struct.unpack_from("<Q", data, 0x20)[0]
        phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
        for index in range(phnum):
            kind, _, offset, _, _, size = struct.unpack_from(
                "<IIQQQQ", data, phoff + index * phentsize
            )
            if kind != _PT_NOTE:
                continue
            at, end = offset, offset + size
            while at + 12 <= end:
                name_size, desc_size, note_kind = struct.unpack_from("<III", data, at)
                name = data[at + 12 : at + 12 + name_size].rstrip(b"\0")
                desc_at = at + 12 + ((name_size + 3) & ~3)
                if name == b"GNU" and note_kind == _NT_GNU_BUILD_ID:
                    return data[desc_at : desc_at + desc_size].hex()
                at = desc_at + ((desc_size + 3) & ~3)
    except (OSError, struct.error, IndexError):
        return None
    return None


def gcc_runtime_files(appdir: Path) -> list[Path]:
    return sorted(
        p
        for p in appdir.rglob("*")
        if _GCC_RUNTIME_FILE.match(p.name) and p.is_file() and not p.is_symlink() and is_elf(p)
    )


def collect_gcc_runtime(appdir: Path, out: Path, pins: Mapping[str, Any]) -> None:
    """Fetches the source package of each GCC runtime library found in `appdir`. Stops when a file
    is a build the pins do not name, or when a pinned library is not there at all: numpy was
    changed, and the pins must be brought up to date before a release goes out without the source
    of what it carries."""
    wanted = pins["gcc_runtime"]
    found: dict[str, list[str]] = {name: [] for name in wanted["libraries"]}
    for path in gcc_runtime_files(appdir):
        kind = _GCC_RUNTIME_FILE.match(path.name)
        assert kind is not None
        name = f"lib{kind.group(1)}"
        relative = path.relative_to(appdir).as_posix()
        if name not in wanted["libraries"]:
            raise SourceError(f"{relative} is a GCC runtime library the pins do not name")
        have = build_id(path)
        if have != wanted["libraries"][name]["build_id"]:
            raise SourceError(
                f"{relative} has build id {have}, not the {wanted['libraries'][name]['build_id']} "
                "installer/source-pins.json gcc_runtime pins: numpy changed, update the pins"
            )
        found[name].append(relative)
    missing = [name for name, files in found.items() if not files]
    if missing:
        raise SourceError(
            f"no {', '.join(missing)} in {appdir}: installer/source-pins.json gcc_runtime is stale"
        )
    manifest = read_manifest(out)
    libraries: dict[str, Any] = {}
    for name, files in found.items():
        pin = wanted["libraries"][name]
        archive = pin["source"]
        data, base = fetch_from(wanted["mirrors"], archive["name"])
        if hashlib.sha256(data).hexdigest() != archive["sha256"] or len(data) != archive["size"]:
            raise SourceError(f"{archive['name']} is not the file installer/source-pins.json pins")
        print(f"{archive['name']}: {base}", flush=True)
        target = out / "gcc-runtime" / archive["name"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        libraries[name] = {
            **{key: pin[key] for key in ("soname", "license", "gcc", "binary_package", "build_id")},
            "source": {"name": archive["name"], "sha256": archive["sha256"], "from": base},
            "files": files,
        }
    manifest["gcc_runtime"] = {"numpy": wanted["numpy"], "libraries": libraries}
    manifest.update(platform="linux", pins=dict(pins))
    write_manifest(out, manifest)
    print(f"GCC runtime source for {', '.join(libraries)}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    btbn = commands.add_parser("btbn")
    btbn.add_argument("--platform", choices=("windows", "linux"), required=True)
    ubuntu = commands.add_parser("ubuntu")
    ubuntu.add_argument("--appdir", type=Path, required=True)
    gcc_runtime = commands.add_parser("gcc-runtime")
    gcc_runtime.add_argument("--appdir", type=Path, required=True)
    for sub in (btbn, ubuntu, gcc_runtime):
        sub.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        args.out.mkdir(parents=True, exist_ok=True)
        if args.command == "btbn":
            collect_btbn(args.platform, args.out, load_pins())
        elif args.command == "ubuntu":
            collect_ubuntu(args.appdir, args.out)
        else:
            collect_gcc_runtime(args.appdir, args.out, load_pins())
    except (SourceError, OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
