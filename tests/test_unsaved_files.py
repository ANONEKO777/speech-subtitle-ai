"""A save that Windows refuses tells the window which file was not saved."""

from __future__ import annotations

import os
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from manage_support import Rig

from backend.core.subtitle_io import write_text_file
from backend.manager.download import os_error_said
from backend.manager.manifest import MANIFEST_FILE
from backend.manager.selftest_store import SELFTEST_FILE
from backend.manager.settings import SETTINGS_FILE

MODEL = "silero-vad-onnx-v6.2.3"


def refuse_replace(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """The error Windows gives when it will not move the finished temporary file over `name`."""
    real = os.replace

    def replace(src: Any, dst: Any) -> None:
        if Path(dst).name == name:
            raise PermissionError(13, "Access is denied", str(src), 5, str(dst))
        real(src, dst)

    monkeypatch.setattr(os, "replace", replace)


def refuse_create(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """The error of a folder that takes no new file, so the temporary file of `name` is refused."""
    real = os.open

    def opened(path: Any, *args: Any, **kwargs: Any) -> int:
        made = Path(path).name
        if made.startswith(f".{name}.") and made.endswith(".tmp"):
            raise PermissionError(13, "Access is denied", str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", opened)


REFUSALS = (refuse_replace, refuse_create)


def assert_names(notices: list[Any], target: Path) -> None:
    assert [(n["code"], n["params"]) for n in notices] == [
        ("download.locked", {"path": str(target)})
    ]


def assert_refused(reply: Any, target: Path) -> None:
    assert reply.status_code == 409, reply.text
    assert_names(reply.json()["notices"], target)
    assert reply.json()["detail"]["message"].startswith(f"{target} is locked")


@pytest.mark.parametrize("refuse", REFUSALS)
@pytest.mark.parametrize(
    ("route", "body"),
    [("/api/settings", {"ui_language": "ja"}), ("/api/profile", {"profile": None})],
)
def test_a_settings_save_names_the_settings_file(
    rig: Rig,
    monkeypatch: pytest.MonkeyPatch,
    refuse: Callable[[pytest.MonkeyPatch, str], None],
    route: str,
    body: dict[str, Any],
) -> None:
    refuse(monkeypatch, SETTINGS_FILE)

    assert_refused(rig.client.put(route, json=body), rig.data / SETTINGS_FILE)


@pytest.mark.parametrize("refuse", REFUSALS)
def test_a_self_test_that_cannot_be_saved_names_its_file(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, refuse: Callable[[pytest.MonkeyPatch, str], None]
) -> None:
    refuse(monkeypatch, SELFTEST_FILE)

    assert_refused(rig.client.post("/api/runtimes/selftest"), rig.data / SELFTEST_FILE)


@pytest.mark.parametrize("refuse", REFUSALS)
@pytest.mark.parametrize(
    ("method", "route"),
    [
        ("post", f"/api/inventory/{MODEL}/verify"),
        ("delete", f"/api/models/{MODEL}?force=true&reason=cleaning+up+the+test+install"),
    ],
)
def test_a_manifest_that_cannot_be_saved_is_named(
    rig: Rig,
    monkeypatch: pytest.MonkeyPatch,
    refuse: Callable[[pytest.MonkeyPatch, str], None],
    method: str,
    route: str,
) -> None:
    rig.install("models", MODEL)
    refuse(monkeypatch, MANIFEST_FILE)

    assert_refused(getattr(rig.client, method)(route), rig.data / MANIFEST_FILE)


def said_for(target: Path) -> list[str]:
    with pytest.raises(PermissionError) as info:
        write_text_file(target, "new")
    assert ".tmp" not in str(info.value)
    assert str(info.value).count(target.name) == 1
    return [str(n.params["path"]) for n in os_error_said(info.value)[1]]


@pytest.mark.parametrize("refuse", REFUSALS)
def test_any_file_that_cannot_be_written_is_named(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    refuse: Callable[[pytest.MonkeyPatch, str], None],
) -> None:
    target = tmp_path / "zh-TW.json"
    target.write_bytes(b"old")
    refuse(monkeypatch, target.name)

    assert said_for(target) == [str(target)]
    assert [p.name for p in tmp_path.iterdir()] == [target.name]


@pytest.mark.skipif(sys.platform != "win32", reason="POSIX replaces a read-only or open file")
def test_a_real_read_only_or_held_settings_file_is_named(rig: Rig) -> None:
    target = rig.data / SETTINGS_FILE
    assert rig.client.put("/api/settings", json={"ui_language": "en"}).status_code == 200
    target.chmod(stat.S_IREAD)
    try:
        assert_refused(rig.client.put("/api/settings", json={"ui_language": "ja"}), target)
    finally:
        target.chmod(stat.S_IREAD | stat.S_IWRITE)
    with target.open("rb"):
        assert_refused(rig.client.put("/api/settings", json={"ui_language": "ja"}), target)
    assert rig.client.get("/api/settings").json()["ui_language"] == "en"
