from __future__ import annotations

import json
from pathlib import Path

from backend.core.media import MEDIA_EXTENSIONS

SHARED = Path(__file__).resolve().parents[1] / "app/media-extensions.json"


def test_the_window_opens_exactly_the_media_types_the_backend_processes() -> None:
    """The window and its shell read the JSON. A type only the backend has is processed and then
    cannot be opened. A type only the JSON has lets the page read files that are not media."""
    window = json.loads(SHARED.read_text(encoding="utf-8"))
    assert sorted(f".{ext}" for ext in window) == sorted(MEDIA_EXTENSIONS)
