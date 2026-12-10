"""A whole release folder with the Linux files: scripts/linux_release.py adds the AppImage and the
.deb, installer/sign.ps1 signs them, and scripts/check_release_files.py --linux says what it must
hold."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from minisign_support import Signer, pubkey, sign
from test_release_workflow import needs_signing_tools, run_script, signing_checkout

from scripts.check_release_files import LINUX_DEB_PLATFORM, LINUX_PLATFORM, linux_names, problems
from scripts.check_release_files import main as check
from scripts.linux_release import main

VERSION = "1.2.3"
INSTALLER = f"Yimu_{VERSION}_x64-setup.exe"
APPIMAGE, DEB = linux_names(VERSION)
BASE = "https://github.com/o/r/releases/download/v1.2.3/"
SIGNER = Signer(b"\x03" * 32)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def built(tmp_path: Path) -> dict[str, Path]:
    """The release folder of the Windows build and the folder the linux-app artifact unpacks to."""
    release = tmp_path / "release"
    release.mkdir()
    (release / INSTALLER).write_bytes(b"installer")
    (release / "SHA256SUMS.txt").write_text(
        f"{_sha(b'installer')}  {INSTALLER}\n", encoding="utf-8"
    )
    app = tmp_path / "linux-app"
    app.mkdir()
    (app / APPIMAGE).write_bytes(b"\x7fELF appimage")
    (app / DEB).write_bytes(b"!<arch>\ndeb")
    return {"release": release, "app": app}


def _add(built: dict[str, Path], version: str = VERSION) -> int:
    return main([str(built["release"]), version, "--app", str(built["app"])])


def _check(built: dict[str, Path]) -> list[str]:
    return problems(built["release"], VERSION, trusted_key=None, linux=True)


def test_the_linux_files_make_a_whole_release_that_passes(built: dict[str, Path]) -> None:
    assert _add(built) == 0
    assert _check(built) == []
    listed = (built["release"] / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    assert sorted(line.split("  ")[1] for line in listed) == sorted([INSTALLER, APPIMAGE, DEB])


def test_adding_twice_leaves_the_same_release(built: dict[str, Path]) -> None:
    assert _add(built) == 0
    assert _add(built) == 0
    assert _check(built) == []


def test_a_release_without_the_linux_files_is_refused(built: dict[str, Path]) -> None:
    assert _check(built) == [
        f"expected the one AppImage {APPIMAGE}, found []",
        f"expected the one .deb {DEB}, found []",
    ]


def test_an_appimage_of_another_version_is_not_taken(
    built: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert _add(built, "1.2.4") == 1
    assert "expected one file ending _1.2.4_amd64.AppImage" in capsys.readouterr().err


def test_the_names_are_the_ones_tauri_gives_and_have_no_space() -> None:
    assert (APPIMAGE, DEB) == ("Yimu_1.2.3_amd64.AppImage", "Yimu_1.2.3_amd64.deb")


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
        {
            INSTALLER: _signature(b"installer"),
            APPIMAGE: _signature(b"\x7fELF appimage"),
            DEB: _signature(b"!<arch>\ndeb"),
        }
    )
    args = ["-Release", str(release), "-UpdateBaseUrl", BASE, "-Notes", "new"]
    for _ in range(2):  # signing again converges on the same files
        result = run_script(root / "installer" / "sign.ps1", args, env)
        assert result.returncode == 0, result.stdout + result.stderr
    return release


def _signed_check(release: Path) -> list[str]:
    return problems(release, VERSION, trusted_key=pubkey(SIGNER.public), linux=True)


@needs_signing_tools
def test_signing_names_the_appimage_and_the_deb_for_their_updaters(
    built: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    release = _signed_release(built, tmp_path)
    assert _signed_check(release) == []
    assert sorted(p.name for p in release.iterdir()) == sorted(
        [INSTALLER, f"{INSTALLER}.sig", APPIMAGE, f"{APPIMAGE}.sig", DEB, f"{DEB}.sig"]
        + ["latest.json", "SHA256SUMS.txt"]
    )
    latest = json.loads((release / "latest.json").read_text(encoding="utf-8"))
    assert sorted(latest["platforms"]) == sorted(
        [LINUX_PLATFORM, LINUX_DEB_PLATFORM, "windows-x86_64"]
    )
    assert latest["platforms"][LINUX_PLATFORM]["url"] == BASE + APPIMAGE
    assert latest["platforms"][LINUX_DEB_PLATFORM]["url"] == BASE + DEB
    capsys.readouterr()
    assert check([str(release), VERSION, "--linux"]) == 1
    assert f"{DEB}.sig was made with key" in capsys.readouterr().err


@needs_signing_tools
def test_a_deb_changed_after_signing_is_refused(built: dict[str, Path], tmp_path: Path) -> None:
    release = _signed_release(built, tmp_path)
    (release / DEB).write_bytes(b"another deb")
    out = _signed_check(release)
    assert f"{DEB}: its SHA-256 is not the one in SHA256SUMS.txt" in out
    assert any(line.startswith(f"{DEB}.sig does not verify") for line in out)
