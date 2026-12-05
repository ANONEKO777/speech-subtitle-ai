"""scripts/mac_release.py and what scripts/check_release_files.py asks of a whole release folder."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest
from minisign_support import Signer, pubkey, sign

from scripts import check_release_files
from scripts.check_release_files import RECIPE, mac_names, pinned_sources, problems
from scripts.check_release_files import main as check
from scripts.mac_release import main

VERSION = "1.2.3"
INSTALLER = f"Video-Subtitle-Translator_{VERSION}_x64-setup.exe"
BUILT_DMG = f"Video Subtitle Translator_{VERSION}_aarch64.dmg"
BUILT_UPDATE = "Video Subtitle Translator.app.tar.gz"
DMG, SOURCES, UPDATE = mac_names(VERSION)
BASE = "https://github.com/o/r/releases/download/v1.2.3/"
SIGNER = Signer(b"\x03" * 32)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _windows_release(folder: Path) -> Path:
    folder.mkdir()
    (folder / INSTALLER).write_bytes(b"installer")
    (folder / "SHA256SUMS.txt").write_text(f"{_sha(b'installer')}  {INSTALLER}\n", encoding="utf-8")
    return folder


@pytest.fixture
def built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """A release folder and the folders the Mac build leaves, with pins made to fit."""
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
    update = tmp_path / "update"
    update.mkdir()
    (update / BUILT_UPDATE).write_bytes(b"the app")
    (sources / "ass-1.tar.xz").write_bytes(b"ass")
    (sources / "ff-abc.tar.gz").write_bytes(b"ff")
    for name in RECIPE:
        (sources / name).write_text(name, encoding="utf-8")
    release = _windows_release(tmp_path / "release")
    return {"release": release, "dmg": dmg, "sources": sources, "update": update}


def _add(built: dict[str, Path], version: str = VERSION) -> int:
    folders = ["add", str(built["release"]), version, "--dmg", str(built["dmg"])]
    return main([*folders, "--sources", str(built["sources"]), "--update", str(built["update"])])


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
    assert sorted(line.split("  ")[1] for line in listed) == sorted(
        [INSTALLER, DMG, SOURCES, UPDATE]
    )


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
        f"{UPDATE} is missing: the Mac app could not update itself",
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


def _signature(data: bytes) -> str:
    return sign(SIGNER, data, "timestamp:1\tfile:x\tversion:1.2.3").text()


def _sign_windows(release: Path) -> None:
    """What the installer job of a tag build leaves: the .sig and a latest.json for Windows."""
    signature = _signature(b"installer")
    (release / f"{INSTALLER}.sig").write_text(signature, encoding="utf-8")
    latest = {
        "version": VERSION,
        "notes": "\u7b2c\u4e00\u884c\nsecond",
        "pub_date": "2026-12-06T00:00:00Z",
        "platforms": {"windows-x86_64": {"signature": signature, "url": BASE + INSTALLER}},
    }
    (release / "latest.json").write_text(json.dumps(latest), encoding="utf-8")
    files = [p for p in release.iterdir() if p.name != "SHA256SUMS.txt"]
    lines = "".join(f"{_sha(p.read_bytes())}  {p.name}\n" for p in files)
    (release / "SHA256SUMS.txt").write_text(lines, encoding="utf-8")


def _announce(built: dict[str, Path]) -> int:
    return main(["announce", str(built["release"]), VERSION, "--base-url", BASE])


def _signed_release(built: dict[str, Path]) -> Path:
    release = built["release"]
    _sign_windows(release)
    assert _add(built) == 0
    (release / f"{UPDATE}.sig").write_text(_signature(b"the app"), encoding="utf-8")
    assert _announce(built) == 0
    return release


def _signed_check(release: Path) -> list[str]:
    return problems(release, VERSION, trusted_key=pubkey(SIGNER.public), mac=True)


def test_a_signed_release_names_both_platforms(built: dict[str, Path]) -> None:
    release = _signed_release(built)
    assert _signed_check(release) == []
    latest = json.loads((release / "latest.json").read_text(encoding="utf-8"))
    assert sorted(latest["platforms"]) == ["darwin-aarch64", "windows-x86_64"]
    assert latest["platforms"]["darwin-aarch64"]["url"] == BASE + UPDATE
    assert latest["notes"] == "\u7b2c\u4e00\u884c\nsecond"
    assert _announce(built) == 0
    assert _signed_check(release) == []


def test_a_release_whose_mac_update_was_not_announced_is_refused(built: dict[str, Path]) -> None:
    release = built["release"]
    _sign_windows(release)
    assert _add(built) == 0
    assert _signed_check(release) == [
        f"a signed build needs {INSTALLER}.sig, {UPDATE}.sig and latest.json"
    ]
    signature = release / f"{UPDATE}.sig"
    signature.write_text(_signature(b"the app"), encoding="utf-8")
    with (release / "SHA256SUMS.txt").open("a", encoding="utf-8") as sums:
        sums.write(f"{_sha(signature.read_bytes())}  {signature.name}\n")
    assert _signed_check(release) == [
        "latest.json platforms holds the keys ['windows-x86_64'],"
        " not ['darwin-aarch64', 'windows-x86_64']",
        "latest.json platforms.darwin-aarch64 holds the keys [], not ['signature', 'url']",
        f"latest.json points at None, not at {UPDATE}",
        f"latest.json holds a signature other than {UPDATE}.sig",
    ]


def test_an_update_archive_changed_after_signing_is_refused(built: dict[str, Path]) -> None:
    release = _signed_release(built)
    (release / UPDATE).write_bytes(b"another app")
    out = _signed_check(release)
    assert f"{UPDATE}: its SHA-256 is not the one in SHA256SUMS.txt" in out
    assert any(line.startswith(f"{UPDATE}.sig does not verify") for line in out)


def test_a_latest_json_changed_since_its_build_is_not_taken_over(
    built: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    release = built["release"]
    _sign_windows(release)
    assert _add(built) == 0
    (release / f"{UPDATE}.sig").write_text(_signature(b"the app"), encoding="utf-8")
    (release / "latest.json").write_text('{"platforms": {}}', encoding="utf-8")
    assert _announce(built) == 1
    assert "latest.json: its SHA-256 is not the one in SHA256SUMS.txt" in capsys.readouterr().err


def test_the_command_checks_a_rehearsal_against_the_key_it_is_given(
    built: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    release = _signed_release(built)
    key = tmp_path / "key.pub"
    key.write_text(pubkey(SIGNER.public) + "\n", encoding="utf-8")
    capsys.readouterr()
    assert check([str(release), VERSION, "--mac", "--pubkey", str(key)]) == 0
    assert capsys.readouterr().out.strip() == INSTALLER
    assert check([str(release), VERSION, "--mac"]) == 1
    assert "every installed copy would refuse this update" in capsys.readouterr().err
