"""Checks the folder installer/build.ps1 fills with the files to upload, before they are uploaded.

    python scripts/check_release_files.py <folder> <version> [--unsigned | --pubkey <file>] [--mac]
                                          [--linux] [--windows-sources]

Every file is listed in SHA256SUMS.txt with its hash. There is one installer for the version, with
no space in its name. A signed build also has the installer's .sig and a latest.json that names the
version, the installer and that signature, in the shape installer/sign.ps1 writes, and the .sig
verifies against the updater public key in app/src-tauri/tauri.conf.json the way the app's updater
checks it, which includes naming the version it was signed for; an unsigned build has neither file.
--pubkey checks against the public key in that file instead, for a rehearsal with a throwaway key.
--mac is for the folder of a whole release: it also holds the Mac disk image, one zip with the exact
sources of the programs inside it, each archive as installer/mac-tools.json pins it, and the
archive the Mac app updates itself from, which a signed build signs and names in latest.json as it
does the installer (scripts/mac_release.py adds the files, installer/sign.ps1 signs them).
--linux is for a release folder that also holds the Linux AppImage and .deb, which the Linux app
updates itself from: a signed build signs both and names the AppImage in latest.json as
linux-x86_64 and the .deb as linux-x86_64-deb (scripts/linux_release.py adds them).
--windows-sources is for a release folder that also holds the zip with the corresponding source of
the programs inside the Windows installer; --linux requires the same for the Linux app. Each zip
is what scripts/release_sources.py collected, as installer/source-pins.json pins it, and every
file in it is checked against the SHA-256 in its sources.json (scripts/source_release.py adds it).
Every file must be under 2 GiB, which is GitHub's limit for one release file.
Prints the installer's name. Standard library only.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple, cast

SUMS = "SHA256SUMS.txt"
# GitHub refuses a release asset of 2 GiB or more, and it would refuse it only after the others
# were uploaded to the draft.
ASSET_LIMIT = 2 * 1024**3
ROOT = Path(__file__).resolve().parents[1]
TAURI_CONF = ROOT / "app" / "src-tauri" / "tauri.conf.json"
MAC_PINS = ROOT / "installer" / "mac-tools.json"
SOURCE_PINS = ROOT / "installer" / "source-pins.json"
# What scripts/mac/build_media_tools.py puts beside the archives.
RECIPE = ("README.txt", "build_media_tools.py", "mac-tools.json")

# Ed25519 verification as in RFC 8032 section 6, enough to check a minisign signature.
_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)
_Point = tuple[int, int, int, int]


def _add(a: _Point, b: _Point) -> _Point:
    e = (a[1] + a[0]) * (b[1] + b[0]) - (a[1] - a[0]) * (b[1] - b[0])
    f = 2 * a[2] * b[2] - 2 * a[3] * b[3] * _D
    g = 2 * a[2] * b[2] + 2 * a[3] * b[3] * _D
    h = (a[1] + a[0]) * (b[1] + b[0]) + (a[1] - a[0]) * (b[1] - b[0])
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _times(n: int, a: _Point) -> _Point:
    out: _Point = (0, 1, 1, 0)
    while n:
        if n & 1:
            out = _add(out, a)
        a = _add(a, a)
        n >>= 1
    return out


def _point(y: int, sign: int) -> _Point | None:
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P or (x == 0 and sign):
        return None
    if x & 1 != sign:
        x = _P - x
    return (x, y, 1, x * y % _P)


def _decode(raw: bytes) -> _Point | None:
    y = int.from_bytes(raw, "little")
    return _point(y & (2**255 - 1), y >> 255)


_BASE = _point(4 * pow(5, _P - 2, _P) % _P, 0)


def ed25519_verify(public: bytes, message: bytes, signature: bytes) -> bool:
    a, r = _decode(public), _decode(signature[:32])
    s = int.from_bytes(signature[32:], "little")
    if a is None or r is None or _BASE is None or s >= _L:
        return False
    k = int.from_bytes(hashlib.sha512(signature[:32] + public + message).digest(), "little")
    left, right = _times(s, _BASE), _add(r, _times(k % _L, a))
    return (left[0] * right[2] - right[0] * left[2]) % _P == 0 and (
        left[1] * right[2] - right[1] * left[2]
    ) % _P == 0


def _strict_b64(text: str) -> bytes:
    """Base64 the updater's decoders accept: padded, and nothing in the spare bits."""
    raw = base64.b64decode(text, validate=True)
    if base64.b64encode(raw).decode("ascii") != text:
        raise ValueError("not canonical base64")
    return raw


def _minisign_lines(text: str) -> list[str]:
    """The lines of a Tauri key or signature string, which is a minisign file in base64.

    Split the way Rust's str::lines splits: only at a line feed, dropping one carriage return
    before it.
    """
    *ended, tail = _strict_b64(text).decode("utf-8").split("\n")
    return [line.removesuffix("\r") for line in ended] + ([tail] if tail else [])


_SEMVER = re.compile(
    r"(0|[1-9]\d{0,18})\.(0|[1-9]\d{0,18})\.(0|[1-9]\d{0,18})"
    r"(-(0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(\.(0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*)?"
    r"(\+[0-9a-zA-Z-]+(\.[0-9a-zA-Z-]+)*)?",
    re.ASCII,
)


def _same_version(signed: str, announced: str) -> bool:
    """tauri-plugin-updater's verify_signed_version: semver after stripping "v", else literal."""
    a, b = signed.lstrip("v"), announced.lstrip("v")
    if _SEMVER.fullmatch(a) and _SEMVER.fullmatch(b):
        return a == b
    return signed == announced


def key_id(raw: bytes) -> str:
    """The id minisign prints for the key bytes after the two algorithm bytes."""
    return f"{int.from_bytes(raw[2:10], 'little'):016X}"


def signature_problems(
    data: bytes, signature: str, pubkey: str, name: str, version: str
) -> list[str]:
    """Why the app's updater would refuse `data` with this .sig announced as `version`.

    Checked as tauri-plugin-updater 2.14.1 and minisign-verify 0.3.0 check it.
    """
    try:
        key = _strict_b64(_minisign_lines(pubkey)[1])
    except (ValueError, IndexError):
        return ["the updater pubkey in tauri.conf.json is not a minisign public key"]
    try:
        _, sig_line, trusted, global_line = _minisign_lines(signature)[:4]
        sig = _strict_b64(sig_line)
        global_sig = _strict_b64(global_line)
    except ValueError:
        return [f"{name} is not a minisign signature"]
    if len(key) != 42 or key[:2] != b"Ed":
        return ["the updater pubkey in tauri.conf.json is not an Ed25519 minisign key"]
    point = int.from_bytes(key[10:], "little") & (2**255 - 1)
    if point in (0, 1):
        return ["the updater pubkey in tauri.conf.json is a key minisign-verify refuses"]
    comment = trusted.removeprefix("trusted comment: ")
    if (
        len(sig) != 74
        or len(global_sig) != 64
        or sig[:2] not in (b"Ed", b"ED")
        or comment == trusted
    ):
        return [f"{name} is not a minisign signature"]
    if sig[2:10] != key[2:10]:
        return [
            f"{name} was made with key {key_id(sig)}, but tauri.conf.json trusts key {key_id(key)}:"
            " every installed copy would refuse this update"
        ]
    message = hashlib.blake2b(data).digest() if sig[:2] == b"ED" else data
    if not ed25519_verify(key[10:], message, sig[10:]) or not ed25519_verify(
        key[10:], sig[10:] + comment.encode("utf-8"), global_sig
    ):
        damaged = "the signature or file is damaged"
        return [f"{name} does not verify against key {key_id(key)}: {damaged}"]
    signed = next((f[8:] for f in comment.split("\t") if f.startswith("version:")), None)
    if signed is None:
        return [
            f"{name} names no version, which the app requires of an update:"
            " every installed copy would refuse this update"
        ]
    if not _same_version(signed, version):
        return [
            f"{name} was signed for version {signed}, but latest.json announces {version}:"
            " every installed copy would refuse this update"
        ]
    return []


# latest.json as installer/sign.ps1 writes it. Nothing else passes, because the updater refuses
# more than the values it uses: a "name" key beside "version", a top-level "url" that is not an
# address. It also looks up "windows-x86_64-nsis" before the platform the build writes.
_LATEST_KEYS = ["notes", "platforms", "pub_date", "version"]
_PLATFORM = "windows-x86_64"
MAC_PLATFORM = "darwin-aarch64"
# The updater of an installed .deb looks up "linux-x86_64-deb" first, and an AppImage
# "linux-x86_64-appimage" and then "linux-x86_64" (tauri-plugin-updater 2.14.1, get_urls).
LINUX_PLATFORM = "linux-x86_64"
LINUX_DEB_PLATFORM = "linux-x86_64-deb"
_ENTRY_KEYS = ["signature", "url"]
_RFC3339 = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]([01]\d|2[0-3]):[0-5]\d)", re.ASCII
)
_PLAIN_HTTPS = re.compile(
    r"https://(?!(?:[^/]*\.)?xn--)(?:[a-z0-9-]+\.)*[a-z][a-z0-9-]*(?::\d{1,4})?(?:/[a-z0-9._~%+-]+)+",
    re.ASCII | re.IGNORECASE,
)


def _once(pairs: list[tuple[str, object]]) -> dict[str, object]:
    held = dict(pairs)
    if len(held) != len(pairs):
        raise ValueError(f"a key appears twice among {[key for key, _ in pairs]}")
    return held


def _not_a_number(name: str) -> object:
    raise ValueError(f"{name} is not JSON")


def _json_without_repeats_or_nan(text: str) -> object:
    return json.loads(text, object_pairs_hook=_once, parse_constant=_not_a_number)


def _object(value: object) -> dict[str, Any]:
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def _is_text(value: object) -> bool:
    """A string with no half of a surrogate pair, which JSON can spell and the updater refuses."""
    return isinstance(value, str) and not any("\ud800" <= c <= "\udfff" for c in value)


def _is_time(value: object) -> bool:
    if not isinstance(value, str) or not _RFC3339.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value[:19])
    except ValueError:
        return False
    return True


def _latest_problems(data: object, assets: dict[str, tuple[str, str]], version: str) -> list[str]:
    """`assets` is each platform's file and the text of that file's .sig."""
    top = _object(data)
    platforms = _object(top.get("platforms"))
    entries = {platform: _object(platforms.get(platform)) for platform in assets}
    keys = [("", top, _LATEST_KEYS), (" platforms", platforms, sorted(assets))]
    keys += [(f" platforms.{platform}", entry, _ENTRY_KEYS) for platform, entry in entries.items()]
    out = [
        f"latest.json{where} holds the keys {sorted(held)}, not {wanted}"
        for where, held, wanted in keys
        if sorted(held) != wanted
    ]
    announced = top.get("version")
    if announced != version:
        out.append(f"latest.json names version {announced!r}, not {version}")
    elif not _SEMVER.fullmatch(version):
        unread = "which the updater does not read as a version"
        out.append(f"latest.json names version {announced!r}, {unread}")
    notes, pub_date = top.get("notes"), top.get("pub_date")
    if not _is_text(notes):
        out.append(f"latest.json notes are {notes!r}, not text")
    if not _is_time(pub_date):
        out.append(f"latest.json pub_date is {pub_date!r}, not an RFC 3339 time")
    for platform, (name, signature) in assets.items():
        url = entries[platform].get("url")
        if not str(url).endswith(f"/{name}"):
            out.append(f"latest.json points at {url!r}, not at {name}")
        elif not isinstance(url, str) or not _PLAIN_HTTPS.fullmatch(url):
            out.append(f"latest.json url {url!r} is not a plain https address")
        if entries[platform].get("signature") != signature:
            out.append(f"latest.json holds a signature other than {name}.sig")
    return out


class MacNames(NamedTuple):
    """The Mac files of a release, as it serves them."""

    dmg: str
    sources: str
    update: str


def mac_names(version: str) -> MacNames:
    stem = f"Yimu_{version}"
    return MacNames(
        f"{stem}_aarch64.dmg", f"{stem}_macos-sources.zip", f"{stem}_aarch64.app.tar.gz"
    )


class LinuxNames(NamedTuple):
    """The Linux files of a release, as tauri build names them."""

    appimage: str
    deb: str


def linux_names(version: str) -> LinuxNames:
    stem = f"Yimu_{version}_amd64"
    return LinuxNames(f"{stem}.AppImage", f"{stem}.deb")


def windows_sources_name(version: str) -> str:
    return f"Yimu_{version}_windows-sources.zip"


def linux_sources_name(version: str) -> str:
    return f"Yimu_{version}_linux-sources.zip"


_SOURCE_TEXTS = ("README.txt", "sources.json")
# The libraries a reader asks about first: OpenH264 is the one FFmpeg burns subtitles with.
_SOURCE_LIBRARIES = ("50-openh264", "50-libass")


def _member_digest(held: zipfile.ZipFile, name: str) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with held.open(name) as member:
        while chunk := member.read(1 << 20):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _corresponding_source_problems(archive: Path, platform: str) -> list[str]:
    """What a zip of corresponding source must hold: FFmpeg, the BtbN scripts that built it and
    whisper.cpp at the commits installer/source-pins.json names, one archive for each library
    stage, and for Linux the Ubuntu packages of the system libraries and the source of the GCC
    runtime libraries numpy carries; each file as sources.json lists it."""
    pins = json.loads(SOURCE_PINS.read_text(encoding="utf-8"))
    ffmpeg, btbn, whisper = (pins[k]["commit"] for k in ("ffmpeg", "btbn", "whisper"))
    wanted = [
        *_SOURCE_TEXTS,
        f"FFmpeg/FFmpeg-{ffmpeg}.tar.gz",
        f"FFmpeg-Builds/FFmpeg-Builds-{btbn}.tar.gz",
        f"whisper.cpp/whisper.cpp-{whisper}.tar.gz",
        *(f"libraries/{stage}.tar.xz" for stage in _SOURCE_LIBRARIES),
    ]
    try:
        with zipfile.ZipFile(archive) as held:
            names = set(held.namelist())
            out = [f"{archive.name} lacks {name}" for name in wanted if name not in names]
            if "sources.json" not in names:
                return out
            manifest = json.loads(held.read("sources.json"))
            listed: dict[str, dict[str, Any]] = manifest.get("files", {})
            if manifest.get("platform") != platform:
                out.append(f"{archive.name}: sources.json is for {manifest.get('platform')!r}")
            if manifest.get("pins") != pins:
                out.append(f"{archive.name} was not collected from installer/source-pins.json")
            for name in sorted(names - set(_SOURCE_TEXTS)):
                if name not in listed:
                    out.append(f"{archive.name}: {name} is not in its sources.json")
                elif _member_digest(held, name) != (listed[name]["sha256"], listed[name]["size"]):
                    out.append(f"{archive.name}: {name} is not the file its sources.json lists")
            out += [
                f"{archive.name}: sources.json lists {name}, which is not in it"
                for name in sorted(set(listed) - names)
            ]
            stages = {
                n.removeprefix("libraries/").removesuffix(".tar.xz")
                for n in names
                if n.startswith("libraries/")
            }
            if stages != set(manifest.get("stages", {})) or len(stages) < len(_SOURCE_LIBRARIES):
                out.append(f"{archive.name}: its libraries are not the stages sources.json names")
            if platform == "linux":
                packages = manifest.get("ubuntu", {}).get("sources", [])
                if not packages:
                    out.append(f"{archive.name} holds no Ubuntu source package")
                for package in packages:
                    dsc = f"ubuntu/{package['source']}_{package['version'].split(':')[-1]}/"
                    if not any(n.startswith(dsc) and n.endswith(".dsc") for n in names):
                        out.append(f"{archive.name} lacks the .dsc of {package['source']}")
                for name, pin in pins["gcc_runtime"]["libraries"].items():
                    source = pin["source"]["name"]
                    if f"gcc-runtime/{source}" not in names:
                        out.append(
                            f"{archive.name} lacks gcc-runtime/{source}, the source of {name}"
                        )
                    listed_source = manifest.get("gcc_runtime", {}).get("libraries", {}).get(name)
                    if not listed_source or not listed_source.get("files"):
                        out.append(f"{archive.name}: sources.json names no {name} file in the app")
    except (OSError, zipfile.BadZipFile, ValueError, KeyError, TypeError) as error:
        return [f"{archive.name} cannot be read: {error}"]
    return out


def _linux_problems(folder: Path, version: str, files: list[str]) -> list[str]:
    appimage, deb = linux_names(version)
    images = [n for n in files if n.endswith(".AppImage")]
    packages = [n for n in files if n.endswith(".deb")]
    out = [] if images == [appimage] else [f"expected the one AppImage {appimage}, found {images}"]
    if packages != [deb]:
        out.append(f"expected the one .deb {deb}, found {packages}")
    sources = linux_sources_name(version)
    if sources not in files:
        # The LGPL libraries the AppImage carries may not be published without them.
        return [*out, f"{sources} is missing: the Linux app is not released without its sources"]
    return out + _corresponding_source_problems(folder / sources, "linux")


def _windows_sources_problems(folder: Path, version: str, files: list[str]) -> list[str]:
    sources = windows_sources_name(version)
    if sources not in files:
        return [f"{sources} is missing: the installer is not released without its sources"]
    return _corresponding_source_problems(folder / sources, "windows")


def pinned_sources() -> dict[str, str | None]:
    """Each source archive of the Mac programs by file name, with its SHA-256 where one is pinned
    (a source pinned by its commit has none), named as scripts/mac/build_media_tools.py names it."""
    out: dict[str, str | None] = {}
    for part in json.loads(MAC_PINS.read_text(encoding="utf-8"))["components"]:
        if "commit" in part:
            out[f"{part['name']}-{part['commit']}.tar.gz"] = None
        else:
            out[part["urls"][0].rsplit("/", 1)[-1]] = part["sha256"]
    return out


def _source_problems(archive: Path) -> list[str]:
    try:
        with zipfile.ZipFile(archive) as held:
            names = set(held.namelist())
            out = [
                f"{archive.name} lacks {name}"
                for name in [*pinned_sources(), *RECIPE]
                if name not in names
            ]
            out += [
                f"{archive.name}: {name} is not the archive installer/mac-tools.json pins"
                for name, pin in pinned_sources().items()
                if pin and name in names and hashlib.sha256(held.read(name)).hexdigest() != pin
            ]
    except (OSError, zipfile.BadZipFile) as error:
        return [f"{archive.name} cannot be read: {error}"]
    return out


def _mac_problems(folder: Path, version: str, files: list[str]) -> list[str]:
    dmg, sources, update = mac_names(version)
    images = [n for n in files if n.endswith(".dmg")]
    out = [] if images == [dmg] else [f"expected the one disk image {dmg}, found {images}"]
    if update not in files:
        out.append(f"{update} is missing: the Mac app could not update itself")
    if sources not in files:
        # The LGPL parts of the app may not be published without them.
        return [*out, f"{sources} is missing: the Mac app is not released without its sources"]
    return out + _source_problems(folder / sources)


def problems(
    folder: Path,
    version: str,
    *,
    trusted_key: str | None,
    mac: bool = False,
    linux: bool = False,
    windows_sources: bool = False,
) -> list[str]:
    """`trusted_key` is the updater pubkey a signed build must verify against; None for unsigned.
    `mac` and `linux` are for a release folder that also holds the Mac or the Linux files, and
    `windows_sources` for one that also holds the source of the Windows installer's programs."""
    out: list[str] = []
    files = sorted(p.name for p in folder.iterdir() if p.is_file())
    listed: dict[str, str] = {}
    if SUMS in files:
        for line in (folder / SUMS).read_text(encoding="utf-8").splitlines():
            digest, _, name = line.partition("  ")
            listed[name] = digest
    else:
        out.append(f"{SUMS} is missing")
    for name in files:
        size = (folder / name).stat().st_size
        if size >= ASSET_LIMIT:
            out.append(f"{name} is {size} bytes: GitHub refuses a release file of 2 GiB or more")
        if name == SUMS:
            continue
        with (folder / name).open("rb") as data:
            digest = hashlib.file_digest(data, "sha256").hexdigest()
        if listed.get(name) != digest:
            out.append(f"{name}: its SHA-256 is not the one in {SUMS}")
    out += [f"{SUMS} lists {name}, which is not here" for name in listed.keys() - set(files)]
    if mac:
        out += _mac_problems(folder, version, files)
    if linux:
        out += _linux_problems(folder, version, files)
    if windows_sources:
        out += _windows_sources_problems(folder, version, files)

    installers = [n for n in files if n.endswith(f"_{version}_x64-setup.exe")]
    if len(installers) != 1:
        return [*out, f"expected one installer for {version}, found {installers}"]
    installer = installers[0]
    if " " in installer:
        out.append(f"{installer}: GitHub would rename a file with spaces")

    # What the updater of each platform downloads.
    updates = {_PLATFORM: installer}
    if mac:
        updates[MAC_PLATFORM] = mac_names(version).update
    if linux:
        updates[LINUX_PLATFORM], updates[LINUX_DEB_PLATFORM] = linux_names(version)
    signatures = [folder / f"{name}.sig" for name in updates.values()]
    latest = folder / "latest.json"
    if trusted_key is None:
        signed = [*signatures, latest]
        return out + [f"{p.name} is in an unsigned build" for p in signed if p.exists()]
    if not all(p.exists() for p in [*signatures, latest]):
        wanted = ", ".join(p.name for p in signatures)
        return [*out, f"a signed build needs {wanted} and latest.json"]
    assets: dict[str, tuple[str, str]] = {}
    for (platform, name), signature in zip(updates.items(), signatures, strict=True):
        if not (folder / name).exists():
            return out
        sig_text = signature.read_text(encoding="utf-8").strip()
        assets[platform] = (name, sig_text)
        out += signature_problems(
            (folder / name).read_bytes(), sig_text, trusted_key, signature.name, version
        )
    try:
        data = _json_without_repeats_or_nan(latest.read_text(encoding="utf-8"))
    except (ValueError, RecursionError) as error:
        return [*out, f"latest.json is not JSON the updater can read: {error}"]
    return out + _latest_problems(data, assets, version)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("version")
    parser.add_argument("--mac", action="store_true")
    parser.add_argument("--linux", action="store_true")
    parser.add_argument("--windows-sources", action="store_true")
    key = parser.add_mutually_exclusive_group()
    key.add_argument("--unsigned", action="store_true")
    key.add_argument("--pubkey", type=Path)
    args = parser.parse_args(argv)
    folder, version = args.folder, args.version
    trusted_key = None
    if args.pubkey:
        trusted_key = args.pubkey.read_text(encoding="utf-8").strip()
    elif not args.unsigned:
        trusted_key = json.loads(TAURI_CONF.read_text(encoding="utf-8"))["plugins"]["updater"][
            "pubkey"
        ]
    errors = problems(
        Path(folder),
        version,
        trusted_key=trusted_key,
        mac=args.mac,
        linux=args.linux,
        windows_sources=args.windows_sources,
    )
    for line in errors:
        print(line, file=sys.stderr)
    if errors:
        return 1
    print(next(p.name for p in Path(folder).glob(f"*_{version}_x64-setup.exe")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
