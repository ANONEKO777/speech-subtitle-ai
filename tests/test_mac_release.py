"""scripts/mac_release.py and what scripts/check_release_files.py asks of a whole release folder."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from scripts import check_release_files
from scripts.check_release_files import RECIPE, mac_names, pinned_sources, problems
from scripts.mac_release import main

VERSION = "1.2.3"
INSTALLER = f"Video-Subtitle-Translator_{VERSION}_x64-setup.exe"
BUILT_DMG = f"Video Subtitle Translator_{VERSION}_aarch64.dmg"
DMG, SOURCES = mac_names(VERSION)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _windows_release(folder: Path) -> Path:
    folder.mkdir()
    (folder / INSTALLER).write_bytes(b"installer")
    (folder / "SHA256SUMS.txt").write_text(f"{_sha(b'installer')}  {INSTALLER}\n", encoding="utf-8")
    return folder


@pytest.fixture
def built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """A release folder, the disk image folder and the sources folder, with pins made to fit."""
    pins = {
        "components": [
            {"name": "ass", "urls": ["https://h/ass-1.tar.xz"], "sha256": _sha(b"ass")},
            {"name": "ff", "commit": "abc", "git": "https://h/ff"},
        ]
    }
    pin_file = tmp_path / "mac-tools.json"
    pin_file.write_text(json.dumps(pins), encoding="utf-8")
    monkeypatch.setattr(check_release_files, "MAC_PINS", pin_file)
    dmg, sources = tmp_path / "dmg", tmp_path / "sources"
    dmg.mkdir()
    sources.mkdir()
    (dmg / BUILT_DMG).write_bytes(b"disk image")
    (sources / "ass-1.tar.xz").write_bytes(b"ass")
    (sources / "ff-abc.tar.gz").write_bytes(b"ff")
    for name in RECIPE:
        (sources / name).write_text(name, encoding="utf-8")
    return {"release": _windows_release(tmp_path / "release"), "dmg": dmg, "sources": sources}


def _add(built: dict[str, Path], version: str = VERSION) -> int:
    folders = [str(built["release"]), version, "--dmg", str(built["dmg"])]
    return main([*folders, "--sources", str(built["sources"])])


def _check(built: dict[str, Path]) -> list[str]:
    return problems(built["release"], VERSION, trusted_key=None, mac=True)


def test_the_mac_files_make_a_whole_release_that_passes(built: dict[str, Path]) -> None:
    assert _add(built) == 0
    assert _check(built) == []
    release = built["release"]
    assert (release / DMG).read_bytes() == b"disk image"
    with zipfile.ZipFile(release / SOURCES) as packed:
        assert sorted(packed.namelist()) == sorted(["ass-1.tar.xz", "ff-abc.tar.gz", *RECIPE])
    listed = (release / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    assert sorted(line.split("  ")[1] for line in listed) == sorted([INSTALLER, DMG, SOURCES])


def test_adding_twice_leaves_the_same_release(built: dict[str, Path]) -> None:
    assert _add(built) == 0
    assert _add(built) == 0
    assert _check(built) == []


def test_a_windows_file_changed_before_the_mac_files_are_added_still_fails(
    built: dict[str, Path],
) -> None:
    (built["release"] / INSTALLER).write_bytes(b"swapped")
    assert _add(built) == 0
    assert _check(built) == [f"{INSTALLER}: its SHA-256 is not the one in SHA256SUMS.txt"]


def test_a_release_without_the_mac_files_is_refused(built: dict[str, Path]) -> None:
    assert _check(built) == [
        f"expected the one disk image {DMG}, found []",
        f"{SOURCES} is missing: the Mac app is not released without its sources",
    ]


@pytest.mark.parametrize("gone", ["ass-1.tar.xz", "ff-abc.tar.gz", "build_media_tools.py"])
def test_a_zip_that_lacks_a_source_is_refused(built: dict[str, Path], gone: str) -> None:
    (built["sources"] / gone).unlink()
    assert _add(built) == 0
    assert _check(built) == [f"{SOURCES} lacks {gone}"]


def test_a_source_archive_other_than_the_pinned_one_is_refused(built: dict[str, Path]) -> None:
    (built["sources"] / "ass-1.tar.xz").write_bytes(b"another")
    assert _add(built) == 0
    assert _check(built) == [
        f"{SOURCES}: ass-1.tar.xz is not the archive installer/mac-tools.json pins"
    ]


def test_a_disk_image_of_another_version_is_not_taken(
    built: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert _add(built, "1.2.4") == 1
    assert "expected one file ending _1.2.4_aarch64.dmg" in capsys.readouterr().err


def test_the_pins_of_this_repository_name_one_file_each() -> None:
    parts = json.loads(check_release_files.MAC_PINS.read_text(encoding="utf-8"))["components"]
    assert len(pinned_sources()) == len(parts) > 0
