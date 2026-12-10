"""Adds the zips of corresponding source to the release folder installer/build.ps1 filled.

    python -m scripts.source_release <release> <version> [--windows <folder>] [--linux <folder>]

Each folder is what scripts/release_sources.py collected for that platform. It becomes
`Yimu_<version>_windows-sources.zip` or `Yimu_<version>_linux-sources.zip`, with a line in
SHA256SUMS.txt. The other lines stay as their build wrote them. Running it again replaces what it
added. Standard library only.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from scripts.check_release_files import linux_sources_name, windows_sources_name
from scripts.mac_release import ReleaseError, read_sums, write_sums, zip_sources


def add_source_zips(
    release: Path, version: str, *, windows: Path | None = None, linux: Path | None = None
) -> list[Path]:
    listed = read_sums(release)
    added: list[Path] = []
    for folder, name in (
        (windows, windows_sources_name(version)),
        (linux, linux_sources_name(version)),
    ):
        if folder is not None:
            zip_sources(folder, release / name)
            added.append(release / name)
    if not added:
        raise ReleaseError("name at least one folder of sources")
    write_sums(release, listed, added)
    return added


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("release", type=Path)
    parser.add_argument("version")
    parser.add_argument("--windows", type=Path, help="folder of the Windows sources")
    parser.add_argument("--linux", type=Path, help="folder of the Linux sources")
    args = parser.parse_args(argv)
    try:
        added = add_source_zips(args.release, args.version, windows=args.windows, linux=args.linux)
    except (ReleaseError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for path in added:
        print(f"wrote {path.name} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
