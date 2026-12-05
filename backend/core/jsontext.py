"""`json.loads` for text that came from a file, which may be damaged in any way."""

from __future__ import annotations

import json


def parse_json(text: str) -> object:
    """Raises `ValueError` for every text that cannot be read, one nested too deeply included:
    `json.loads` answers that with a `RecursionError`, which no caller takes for damage."""
    try:
        return json.loads(text)
    except RecursionError as exc:
        raise ValueError("the JSON is nested too deeply") from exc
