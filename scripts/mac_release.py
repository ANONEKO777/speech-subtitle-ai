"""Adds the Mac files to the release folder installer/build.ps1 filled.

    python -m scripts.mac_release <release> <version> --dmg <folder> --sources <folder>
                                  --update <folder>

Copies the disk image and the update archive under names GitHub keeps, makes the folder of sources
one zip, and gives the three their lines in SHA256SUMS.txt. The other lines stay as their build
wrote them, so the check that follows still holds those files to those hashes. Running it again
replaces what it added. It sees no key: installer/sign.ps1 signs the update archive with the
installer and names both in latest.json. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import zipfile
from collections.abc import Sequence
from pathlib import Path

from scripts.check_release_files import SUMS, mac_names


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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("release", type=Path)
    parser.add_argument("version")
    parser.add_argument("--dmg", type=Path, required=True, help="folder with the disk image")
    parser.add_argument("--sources", type=Path, required=True, help="folder of the exact sources")
    parser.add_argument("--update", type=Path, required=True, help="folder with the update archive")
    args = parser.parse_args(argv)
    try:
        added = add_mac_files(args.release, args.version, args.dmg, args.sources, args.update)
    except (ReleaseError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for path in added:
        print(f"wrote {path.name} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
