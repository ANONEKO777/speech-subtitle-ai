"""The uninstaller deletes the data folder only, however the person linked folders inside it.

These build small NSIS programs around `installer/hooks.nsh`. The ones that run a program do so
only on a GitHub runner: nothing an installer compiler made is started on a person's PC. The
release workflow runs them right after it builds the installer, with the NSIS that built it, and
sets VST_REQUIRE_NSIS so that they cannot be skipped there.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parent.parent / "installer" / "hooks.nsh"
ON_A_RUNNER = os.environ.get("GITHUB_ACTIONS") == "true" and sys.platform == "win32"

# What Tauri's template declares and the hook reads.
UNINSTALL = r"""
Var DeleteAppDataCheckboxState
Var UpdateMode
Section Uninstall
  StrCpy $DeleteAppDataCheckboxState 0
  StrCpy $UpdateMode 0
  !insertmacro NSIS_HOOK_POSTUNINSTALL
SectionEnd
"""


def makensis() -> Path:
    places = [
        shutil.which("makensis"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "tauri" / "NSIS" / "makensis.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "NSIS" / "makensis.exe",
    ]
    for place in places:
        if place and Path(place).is_file():
            return Path(place)
    if os.environ.get("VST_REQUIRE_NSIS") == "1":
        pytest.fail("no makensis, so the uninstaller's delete is unproven")
    pytest.skip("makensis is not installed (Tauri downloads it on the first installer build)")


def build(folder: Path, body: str) -> Path:
    program = folder / "probe.exe"
    script = folder / "probe.nsi"
    script.write_text(
        "Unicode true\n!pragma warning error all\n"
        f'Name "probe"\nOutFile "{program}"\nRequestExecutionLevel user\n{body}',
        encoding="utf-8-sig",
    )
    run = subprocess.run(  # noqa: S603
        [str(makensis()), "-V2", str(script)], capture_output=True, text=True, check=False
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return program


def test_the_uninstaller_hook_compiles(tmp_path: Path) -> None:
    build(
        tmp_path,
        f'!include "{HOOKS}"\n'
        + r"""
Section
  WriteUninstaller "$EXEDIR\uninstall.exe"
SectionEnd
"""
        + UNINSTALL,
    )


def linked_data_folder(root: Path) -> tuple[Path, list[Path]]:
    """A data folder with junctions out of it: one at the top, one deeper, and one to an empty
    folder. Returns it and what must outlive it."""
    import _winapi

    outside = root / "outside"
    kept = [outside / "models" / "model.gguf", outside / "videos" / "talk.mp4"]
    for file in kept:
        file.parent.mkdir(parents=True)
        file.write_bytes(b"theirs")
    empty = outside / "empty"
    empty.mkdir()
    data = root / "data"
    (data / "projects" / "one").mkdir(parents=True)
    (data / "projects" / "one" / "project.json").write_bytes(b"{}")
    (data / "settings.json").write_bytes(b"{}")
    _winapi.CreateJunction(str(outside / "models"), str(data / "models"))
    _winapi.CreateJunction(str(outside / "videos"), str(data / "projects" / "one" / "videos"))
    _winapi.CreateJunction(str(empty), str(data / "empty"))
    return data, [*kept, empty]


def run_silently(program: Path) -> None:
    subprocess.run([str(program), "/S"], check=True, timeout=60)  # noqa: S603


@pytest.mark.skipif(not ON_A_RUNNER, reason="runs a built NSIS program: GitHub runners only")
def test_deleting_the_data_folder_leaves_what_its_links_point_at(tmp_path: Path) -> None:
    data, kept = linked_data_folder(tmp_path)
    program = build(
        tmp_path,
        f'!include "{HOOKS}"\n'
        + r"""
!insertmacro VST_FOLDER_LINKS_FUNCTION ""
Section
  !insertmacro VST_DELETE_FOLDER "" "$EXEDIR\data"
  WriteUninstaller "$EXEDIR\uninstall.exe"
SectionEnd
"""
        + UNINSTALL,
    )

    run_silently(program)

    assert not os.path.lexists(data)
    assert [path for path in kept if not path.exists()] == []


@pytest.mark.skipif(not ON_A_RUNNER, reason="runs a built NSIS program: GitHub runners only")
def test_a_plain_recursive_delete_does_go_through_a_junction(tmp_path: Path) -> None:
    """Why the hook removes the junctions first. When NSIS stops doing this, this fails."""
    data, kept = linked_data_folder(tmp_path)
    program = build(
        tmp_path,
        r"""
Section
  RMDir /r "$EXEDIR\data"
SectionEnd
""",
    )

    run_silently(program)

    assert not os.path.lexists(data)
    assert not kept[0].exists()
