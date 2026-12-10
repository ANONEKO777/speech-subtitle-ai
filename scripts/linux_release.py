"""Adds the Linux files to the release folder installer/build.ps1 filled.

    python -m scripts.linux_release <release> <version> --app <folder>

Copies the AppImage and the .deb that .github/workflows/linux-bundle.yml built into the folder,
under the names scripts/check_release_files.py expects, and gives the two their lines in
SHA256SUMS.txt. The other lines stay as their build wrote them. Running it again replaces what it
added. It sees no key: installer/sign.ps1 signs both, which are what the Linux app updates itself
from, and names them in latest.json. Standard library only.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from scripts.check_release_files import linux_names
from scripts.mac_release import ReleaseError, only_file, read_sums, write_sums


def add_linux_files(release: Path, version: str, app_dir: Path) -> list[Path]:
    listed = read_sums(release)
    names = linux_names(version)
    added = [release / names.appimage, release / names.deb]
    for built, dest in zip(
        (
            only_file(app_dir, f"_{version}_amd64.AppImage"),
            only_file(app_dir, f"_{version}_amd64.deb"),
        ),
        added,
        strict=True,
    ):
        shutil.copyfile(built, dest)
    write_sums(release, listed, added)
    return added


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("release", type=Path)
    parser.add_argument("version")
    parser.add_argument("--app", type=Path, required=True, help="folder with the AppImage and .deb")
    args = parser.parse_args(argv)
    try:
        added = add_linux_files(args.release, args.version, args.app)
    except (ReleaseError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for path in added:
        print(f"wrote {path.name} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
