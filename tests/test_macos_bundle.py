"""What the backend does with the programs the Mac app carries (`$VST_BUNDLE_DIR`), with the Mac
faked on whatever runs the tests. The files are stand-ins; the real programs are built and tried on
a macOS runner (.github/workflows/mac-bundle.yml)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api import inventory, profile, runtimes
from backend.core import render
from backend.core.audio import find_tool
from backend.core.notices import notices_of
from backend.manager import registry as registry_module
from backend.manager.context import build_context
from backend.manager.hardware import Hardware
from backend.manager.platforms import MACOS_ARM64, WIN_X64
from backend.manager.profiles import ProfileId
from backend.manager.runtimes import Origin, local_program, runtime_executable
from backend.manager.secrets import UnavailableSecretStore
from backend.manager.storage import Storage
from backend.manager.switch import requirements

MAC = registry_module.load(platform=MACOS_ARM64)
WHISPER = "whispercpp-b5454-macos-metal"


class Idle:
    def busy(self) -> bool:
        return False


def put(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"program")
    return path


@pytest.fixture
def nothing_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    def which(name: str, mode: int = 0, path: str | None = None) -> str | None:
        return None

    monkeypatch.setattr(shutil, "which", which)


@pytest.fixture
def app_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The resource folder of a packaged Mac app, named to the backend as the shell names it."""
    folder = tmp_path / "Resources"
    put(folder / "runtimes" / WHISPER / "whisper-cli")
    put(folder / "ffmpeg" / "ffmpeg")
    monkeypatch.setenv("VST_BUNDLE_DIR", str(folder))
    return folder


def on_path(monkeypatch: pytest.MonkeyPatch, program: Path) -> None:
    def which(name: str, mode: int = 0, path: str | None = None) -> str | None:
        return str(program) if path is None else None

    monkeypatch.setattr(shutil, "which", which)


def test_the_program_inside_the_app_is_found_without_any_build(
    tmp_path: Path, app_folder: Path, nothing_on_path: None
) -> None:
    storage = Storage(tmp_path / "data")

    found = runtime_executable(WHISPER, MAC, storage)

    assert found == app_folder / "runtimes" / WHISPER / "whisper-cli"


def test_one_built_into_the_runtimes_folder_comes_before_the_one_inside_the_app(
    tmp_path: Path, app_folder: Path, nothing_on_path: None
) -> None:
    storage = Storage(tmp_path / "data")
    own = put(storage.runtime_dir(MAC.runtimes[WHISPER]) / "whisper-cli")

    found = local_program(MAC.runtimes[WHISPER], storage)

    assert found is not None
    assert (found.path, found.origin) == (own, Origin.OWN)


def test_the_one_inside_the_app_comes_before_one_on_path(
    tmp_path: Path, app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_path(monkeypatch, put(tmp_path / "homebrew" / "whisper-cli"))

    found = local_program(MAC.runtimes[WHISPER], Storage(tmp_path / "data"))

    assert found is not None and found.origin is Origin.BUNDLED


def test_without_the_variable_nothing_is_taken_from_an_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, nothing_on_path: None
) -> None:
    monkeypatch.delenv("VST_BUNDLE_DIR", raising=False)

    assert runtime_executable(WHISPER, MAC, Storage(tmp_path / "data")) is None


def test_a_build_for_another_version_inside_the_app_is_not_taken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, nothing_on_path: None
) -> None:
    folder = tmp_path / "Resources"
    put(folder / "runtimes" / "whispercpp-b1-macos-metal" / "whisper-cli")
    monkeypatch.setenv("VST_BUNDLE_DIR", str(folder))

    assert runtime_executable(WHISPER, MAC, Storage(tmp_path / "data")) is None


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr("platform.machine", lambda: "arm64")
    hardware = Hardware(None, None, None, 36 * 1024, 500_000, MACOS_ARM64, "Apple M3 Pro")
    ctx = build_context(
        tmp_path / "data", MAC, detect_hardware=lambda: hardware, secrets=UnavailableSecretStore()
    )
    app = FastAPI()
    app.state.manager = ctx
    app.state.jobs = Idle()
    for module in (runtimes, inventory, profile):
        app.include_router(module.router)
    found: Any = TestClient(app)
    found.ctx = ctx
    return found


def row(client: Any, asset_id: str = WHISPER) -> dict[str, Any]:
    return {e["id"]: e for e in client.get("/api/inventory").json()["assets"]}[asset_id]


def test_the_models_page_row_of_a_program_inside_the_app(
    client: Any, app_folder: Path, nothing_on_path: None
) -> None:
    found = row(client)

    assert (found["state"], found["bundled"], found["found_outside_runtimes"]) == (
        "installed",
        True,
        False,
    )
    assert found["installed_version"] == found["version"] == "b5454"
    assert found["path"] == str(app_folder / "runtimes" / WHISPER / "whisper-cli")
    assert [e["id"] for e in client.get("/api/inventory").json()["assets"] if e["bundled"]] == [
        WHISPER
    ]


def test_no_profile_asks_to_build_what_the_app_carries(
    client: Any, app_folder: Path, nothing_on_path: None
) -> None:
    missing = {m.id for m in requirements(client.ctx, ProfileId.METAL_32GB).missing}

    assert WHISPER not in missing
    assert "llama.cpp-b12068-macos-metal" in missing


@pytest.mark.parametrize("force", [False, True])
def test_the_program_inside_the_app_is_never_deleted(
    client: Any, app_folder: Path, nothing_on_path: None, force: bool
) -> None:
    program = app_folder / "runtimes" / WHISPER / "whisper-cli"

    reply = client.delete(f"/api/runtimes/{WHISPER}", params={"force": force, "reason": "x" * 20})

    assert reply.status_code == 400
    assert reply.json()["detail"]["can_force"] is False
    assert "came inside the app" in reply.json()["detail"]["message"]
    assert program.read_bytes() == b"program"


def test_a_build_of_ones_own_can_be_deleted_and_the_app_one_takes_over(
    client: Any, app_folder: Path, nothing_on_path: None
) -> None:
    folder = client.ctx.storage.runtime_dir(MAC.runtimes[WHISPER])
    put(folder / "whisper-cli")
    assert row(client)["bundled"] is False

    reply = client.delete(f"/api/runtimes/{WHISPER}", params={"force": True, "reason": "x" * 20})

    assert reply.status_code == 204
    assert (row(client)["state"], row(client)["bundled"]) == ("installed", True)


def test_the_update_check_says_the_program_changes_with_the_app(
    client: Any, app_folder: Path, nothing_on_path: None
) -> None:
    items = {i["id"]: i for i in client.post("/api/updates/check").json()["items"]}

    assert (items[WHISPER]["status"], items[WHISPER]["installable"]) == ("unknown", False)
    assert [n["code"] for n in items[WHISPER]["message_notices"]] == ["updates.inTheApp"]


def test_the_licenses_say_when_the_app_carries_ffmpeg(client: Any, app_folder: Path) -> None:
    assert client.get("/api/licenses").json()["ffmpeg_in_app"] is True


def test_the_licenses_answer_is_unchanged_where_nothing_is_bundled(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VST_BUNDLE_DIR", raising=False)

    assert set(client.get("/api/licenses").json()) == {"licenses"}


def test_a_windows_machine_has_no_runtime_that_could_come_from_an_app(app_folder: Path) -> None:
    windows = registry_module.load(platform=WIN_X64)

    assert not [r for r in windows.runtimes.values() if r.is_local_build]


def encoder_that_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[Any]:
        if "-encoders" in command:
            return subprocess.CompletedProcess(command, 0, stdout=" V....D h264_videotoolbox\n")
        return subprocess.CompletedProcess(command, 1, stdout=b"", stderr=b"no encoder")

    render._video_encoder.cache_clear()  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(render.subprocess, "run", run)


@pytest.mark.parametrize(
    ("inside_the_app", "code"),
    [(True, "render.noH264MacBundled"), (False, "render.noH264Mac")],
)
def test_a_failing_encoder_asks_for_homebrew_only_when_homebrew_could_help(
    app_folder: Path, monkeypatch: pytest.MonkeyPatch, inside_the_app: bool, code: str
) -> None:
    encoder_that_fails(monkeypatch)
    ffmpeg = str(app_folder / "ffmpeg" / "ffmpeg") if inside_the_app else "/opt/homebrew/bin/ffmpeg"

    with pytest.raises(render.EncoderMissing) as caught:
        render._video_encoder(ffmpeg, "darwin")  # pyright: ignore[reportPrivateUsage]

    assert [n.code for n in notices_of(caught.value)] == [code]
    assert ("brew" in str(caught.value)) is not inside_the_app


def test_the_folder_the_shell_names_for_ffmpeg_is_used_before_path(
    tmp_path: Path, app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    named, on_the_path = app_folder / "ffmpeg" / name, tmp_path / "bin" / name
    for program in (named, on_the_path):
        put(program).chmod(0o755)
    monkeypatch.setenv("VST_FFMPEG_DIR", str(named.parent))
    monkeypatch.setenv("PATH", str(on_the_path.parent))

    assert find_tool("ffmpeg", system="darwin") == named
