"""Adds the Mac files to the release folder installer/build.ps1 filled.

    python -m scripts.mac_release add <release> <version> --dmg <folder> --sources <folder>
                                      --update <folder>
    python -m scripts.mac_release announce <release> <version> --base-url <https folder>

`add` copies the disk image and the update archive under names GitHub keeps and makes the folder of
sources one zip. `announce` runs after the update archive was signed: it puts the Mac entry into the
latest.json the Windows build wrote. Each gives its files their lines in SHA256SUMS.txt. The other
lines stay as their build wrote them, so the check that follows still holds those files to those
hashes. Running either again replaces what it added. Neither sees a key. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from collections.abc import Sequence
from pathlib import Path

from scripts.check_release_files import MAC_PLATFORM, SUMS, mac_names


class ReleaseError(Exception):
    pass


def only_file(folder: Path, suffix: str) -> Path:
    found = sorted(p for p in folder.iterdir() if p.is_file() and p.name.endswith(suffix))
    if len(found) != 1:
        names = [p.name for p in found]
        raise ReleaseError(f"expected one file ending {suffix} in {folder}, found {names}")
    return found[0]


def read_sums(release: Path) -> dict[str, str]:
    listed: dict[str, str] = {}
    for line in (release / SUMS).read_text(encoding="utf-8").splitlines():
        digest, _, name = line.partition("  ")
        listed[name] = digest
    return listed


def write_sums(release: Path, listed: dict[str, str], added: Sequence[Path]) -> None:
    for path in added:
        with path.open("rb") as data:
            listed[path.name] = hashlib.file_digest(data, "sha256").hexdigest()
    lines = "".join(f"{listed[name]}  {name}\n" for name in sorted(listed))
    (release / SUMS).write_bytes(lines.encode("utf-8"))


def zip_sources(sources: Path, out: Path) -> None:
    files = sorted(p for p in sources.rglob("*") if p.is_file())
    if not files:
        raise ReleaseError(f"{sources} holds no sources")
    # Stored, not deflated: the archives are compressed already.
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as packed:
        for path in files:
            packed.write(path, path.relative_to(sources).as_posix())


def add_mac_files(
    release: Path, version: str, dmg_dir: Path, sources: Path, update_dir: Path
) -> list[Path]:
    listed = read_sums(release)
    image = only_file(dmg_dir, f"_{version}_aarch64.dmg")
    archive = only_file(update_dir, ".app.tar.gz")
    names = mac_names(version)
    shutil.copyfile(image, release / names.dmg)
    shutil.copyfile(archive, release / names.update)
    zip_sources(sources, release / names.sources)
    added = [release / names.dmg, release / names.update, release / names.sources]
    write_sums(release, listed, added)
    return added


def announce_mac_update(release: Path, version: str, base_url: str) -> list[Path]:
    listed = read_sums(release)
    name = mac_names(version).update
    signature, latest = release / f"{name}.sig", release / "latest.json"
    if not signature.is_file():
        raise ReleaseError(f"{signature.name} is missing: sign {name} first")
    if not latest.is_file():
        raise ReleaseError("latest.json is missing: the Windows build writes it")
    # It is about to get a new hash, so it has to be the file that was listed.
    if listed.get(latest.name) != hashlib.sha256(latest.read_bytes()).hexdigest():
        raise ReleaseError(f"latest.json: its SHA-256 is not the one in {SUMS}")
    data = json.loads(latest.read_text(encoding="utf-8"))
    data["platforms"][MAC_PLATFORM] = {
        "signature": signature.read_text(encoding="utf-8").strip(),
        "url": f"{base_url.rstrip('/')}/{name}",
    }
    latest.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    added = [signature, latest]
    write_sums(release, listed, added)
    return added


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add")
    announce = commands.add_parser("announce")
    for command in (add, announce):
        command.add_argument("release", type=Path)
        command.add_argument("version")
    add.add_argument("--dmg", type=Path, required=True, help="folder with the disk image")
    add.add_argument("--sources", type=Path, required=True, help="folder of the exact sources")
    add.add_argument("--update", type=Path, required=True, help="folder with the update archive")
    announce.add_argument("--base-url", required=True, help="https folder that serves the release")
    args = parser.parse_args(argv)
    try:
        if args.command == "add":
            added = add_mac_files(args.release, args.version, args.dmg, args.sources, args.update)
        else:
            added = announce_mac_update(args.release, args.version, args.base_url)
    except (ReleaseError, OSError, ValueError, KeyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for path in added:
        print(f"wrote {path.name} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
