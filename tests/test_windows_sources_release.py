"""The zip with the corresponding source of the Windows installer's programs
(scripts/source_release.py adds it, scripts/check_release_files.py --windows-sources checks it)."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest
from source_zip_support import source_folder

from scripts.check_release_files import problems, windows_sources_name
from scripts.source_release import add_source_zips
from scripts.source_release import main as add

VERSION = "1.2.3"
INSTALLER = f"Yimu_{VERSION}_x64-setup.exe"
SOURCES = windows_sources_name(VERSION)


@pytest.fixture
def release(tmp_path: Path) -> Path:
    folder = tmp_path / "release"
    folder.mkdir()
    (folder / INSTALLER).write_bytes(b"installer")
    digest = hashlib.sha256(b"installer").hexdigest()
    (folder / "SHA256SUMS.txt").write_text(f"{digest}  {INSTALLER}\n", encoding="utf-8")
    return folder


def _check(folder: Path) -> list[str]:
    return problems(folder, VERSION, trusted_key=None, windows_sources=True)


def test_the_name_has_no_space_and_names_the_platform() -> None:
    assert SOURCES == "Yimu_1.2.3_windows-sources.zip"


def test_a_release_without_the_zip_is_refused(release: Path) -> None:
    assert _check(release) == [
        f"{SOURCES} is missing: the installer is not released without its sources"
    ]


def test_the_zip_makes_the_release_pass_and_is_listed_with_its_hash(
    release: Path, tmp_path: Path
) -> None:
    add_source_zips(release, VERSION, windows=source_folder(tmp_path, "windows"))
    assert _check(release) == []
    listed = (release / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    assert [line.split("  ")[1] for line in listed] == sorted([INSTALLER, SOURCES])
    digest = hashlib.sha256((release / SOURCES).read_bytes()).hexdigest()
    assert f"{digest}  {SOURCES}" in listed


def test_the_installer_alone_still_passes_without_the_flag(release: Path) -> None:
    assert problems(release, VERSION, trusted_key=None) == []


def test_a_library_changed_after_the_manifest_was_written_is_refused(
    release: Path, tmp_path: Path
) -> None:
    folder = source_folder(tmp_path, "windows")
    (folder / "libraries" / "50-openh264.tar.xz").write_bytes(b"other")
    add_source_zips(release, VERSION, windows=folder)
    assert _check(release) == [
        f"{SOURCES}: libraries/50-openh264.tar.xz is not the file its sources.json lists"
    ]


def test_a_file_the_manifest_does_not_list_is_refused(release: Path, tmp_path: Path) -> None:
    folder = source_folder(tmp_path, "windows")
    (folder / "libraries" / "extra.tar.xz").write_bytes(b"x")
    add_source_zips(release, VERSION, windows=folder)
    assert any("extra.tar.xz is not in its sources.json" in line for line in _check(release))


def test_a_zip_without_the_pinned_ffmpeg_is_refused(release: Path, tmp_path: Path) -> None:
    folder = source_folder(tmp_path, "windows")
    next((folder / "FFmpeg").iterdir()).unlink()
    add_source_zips(release, VERSION, windows=folder)
    assert any(line.startswith(f"{SOURCES} lacks FFmpeg/FFmpeg-") for line in _check(release))


def test_a_zip_that_is_not_a_zip_is_refused_not_crashed_on(release: Path) -> None:
    (release / SOURCES).write_bytes(b"not a zip")
    problem = _check(release)
    assert any("cannot be read" in line for line in problem)


def test_the_zip_keeps_each_file_under_its_own_name(release: Path, tmp_path: Path) -> None:
    add_source_zips(release, VERSION, windows=source_folder(tmp_path, "windows"))
    with zipfile.ZipFile(release / SOURCES) as packed:
        names = packed.namelist()
    assert "sources.json" in names
    assert "README.txt" in names
    assert "libraries/50-libass.tar.xz" in names


def test_asking_for_no_folder_is_an_error(
    release: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert add([str(release), VERSION]) == 1
    assert "at least one folder" in capsys.readouterr().err
