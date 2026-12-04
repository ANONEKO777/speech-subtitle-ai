"""`settings.json` is read while it is saved: the window asks for the language list, which reads
the file, in the same moment it saves the window language. On Windows an open file cannot be
replaced."""

from __future__ import annotations

import sys
import threading
from dataclasses import replace
from pathlib import Path

import pytest

from backend.manager.settings import (
    SETTINGS_FILE,
    AppSettings,
    SettingsStore,
    UiLanguage,
    load_settings,
)

JAPANESE = replace(AppSettings(), ui_language=UiLanguage.JA)


@pytest.mark.skipif(sys.platform != "win32", reason="POSIX replaces a file that is open")
def test_a_save_waits_for_a_reader_that_holds_the_file(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path)
    store.save(AppSettings())
    reader = (tmp_path / SETTINGS_FILE).open("rb")
    release = threading.Timer(0.1, reader.close)
    release.start()
    try:
        store.save(JAPANESE)
    finally:
        release.join()

    assert load_settings(tmp_path).ui_language is UiLanguage.JA
    assert [p.name for p in tmp_path.iterdir()] == [SETTINGS_FILE]


def test_a_read_that_meets_a_save_tries_again_instead_of_using_the_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    SettingsStore(tmp_path).save(JAPANESE)
    real = Path.read_text
    refusals = [PermissionError(13, "Access is denied")] * 2

    def read(path: Path, encoding: str | None = None) -> str:
        if path.name == SETTINGS_FILE and refusals:
            raise refusals.pop()
        return real(path, encoding=encoding)

    monkeypatch.setattr(Path, "read_text", read)

    store = SettingsStore(tmp_path)

    assert store.current.ui_language is UiLanguage.JA
    assert store.problem is None
