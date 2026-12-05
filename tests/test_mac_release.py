"""A whole release folder: scripts/mac_release.py adds the Mac files, installer/sign.ps1 signs it,
and scripts/check_release_files.py --mac says what it must hold."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest
from minisign_support import Signer, pubkey, sign
from test_release_workflow import needs_signing_tools, run_script, signing_checkout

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
    folders = [str(built["release"]), version, "--dmg", str(built["dmg"])]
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


def _signed_release(built: dict[str, Path], tmp_path: Path) -> Path:
    """The release folder after installer/sign.ps1, with a stand-in for the Tauri CLI."""
    assert _add(built) == 0
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    root, _, env, _ = signing_checkout(checkout)
    release = built["release"]
    env["FAKE_SIGNATURES"] = json.dumps(
        {INSTALLER: _signature(b"installer"), UPDATE: _signature(b"the app")}
    )
    # As a secret pasted into GitHub may arrive.
    env["TAURI_SIGNING_PRIVATE_KEY"] = "not-a-real-key\r\n"
    env["TAURI_SIGNING_PRIVATE_KEY_PASSWORD"] = "not-a-real-password \n"
    env["FAKE_ENV"] = str(tmp_path / "env.json")
    args = ["-Release", str(release), "-UpdateBaseUrl", BASE, "-Notes", "\u7b2c\u4e00\u884c"]
    for _ in range(2):  # signing again converges on the same files
        result = run_script(root / "installer" / "sign.ps1", args, env)
        assert result.returncode == 0, result.stdout + result.stderr
    return release


def _signed_check(release: Path) -> list[str]:
    return problems(release, VERSION, trusted_key=pubkey(SIGNER.public), mac=True)


@needs_signing_tools
def test_signing_a_whole_release_signs_and_names_both_updates(
    built: dict[str, Path], tmp_path: Path
) -> None:
    release = _signed_release(built, tmp_path)
    assert _signed_check(release) == []
    assert sorted(p.name for p in release.iterdir()) == sorted(
        [INSTALLER, f"{INSTALLER}.sig", DMG, SOURCES, UPDATE, f"{UPDATE}.sig"]
        + ["latest.json", "SHA256SUMS.txt"]
    )
    latest = json.loads((release / "latest.json").read_text(encoding="utf-8"))
    assert sorted(latest["platforms"]) == ["darwin-aarch64", "windows-x86_64"]
    assert latest["platforms"]["darwin-aarch64"]["url"] == BASE + UPDATE
    assert latest["notes"] == "\u7b2c\u4e00\u884c"
    held = json.loads((tmp_path / "env.json").read_text(encoding="utf-8"))
    assert held == ["not-a-real-key", "not-a-real-password"]


def test_a_signed_check_of_an_unsigned_release_is_refused(built: dict[str, Path]) -> None:
    assert _add(built) == 0
    assert _signed_check(built["release"]) == [
        f"a signed build needs {INSTALLER}.sig, {UPDATE}.sig and latest.json"
    ]


@needs_signing_tools
def test_a_release_whose_latest_json_leaves_out_the_mac_is_refused(
    built: dict[str, Path], tmp_path: Path
) -> None:
    release = _signed_release(built, tmp_path)
    latest = release / "latest.json"
    data = json.loads(latest.read_text(encoding="utf-8"))
    del data["platforms"]["darwin-aarch64"]
    latest.write_text(json.dumps(data), encoding="utf-8")
    assert f"latest.json points at None, not at {UPDATE}" in _signed_check(release)


@needs_signing_tools
def test_an_update_archive_changed_after_signing_is_refused(
    built: dict[str, Path], tmp_path: Path
) -> None:
    release = _signed_release(built, tmp_path)
    (release / UPDATE).write_bytes(b"another app")
    out = _signed_check(release)
    assert f"{UPDATE}: its SHA-256 is not the one in SHA256SUMS.txt" in out
    assert any(line.startswith(f"{UPDATE}.sig does not verify") for line in out)


@needs_signing_tools
def test_the_command_checks_a_rehearsal_against_the_key_it_is_given(
    built: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    release = _signed_release(built, tmp_path)
    key = tmp_path / "key.pub"
    key.write_text(pubkey(SIGNER.public) + "\n", encoding="utf-8")
    capsys.readouterr()
    assert check([str(release), VERSION, "--mac", "--pubkey", str(key)]) == 0
    assert capsys.readouterr().out.strip() == INSTALLER
    assert check([str(release), VERSION, "--mac"]) == 1
    assert "every installed copy would refuse this update" in capsys.readouterr().err
