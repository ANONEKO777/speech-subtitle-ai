"""The rows of the table that says how a talk in Japanese and English is translated into each
target.

A cue of the talk is spoken in one of the two, so it is translated by the route of its own language:
a Japanese cue by the row of `ja_routes` for the target, an English cue as an English talk is
(`SourceLanguage.toward` routes each member). A cue spoken in the target language itself is its own
translation, so the English of an English translation keeps the interpreter's words as said.

What belongs to the talk as a whole, the summary notes and the screens, follows the Japanese row:
the notes are checked for kana left in them, and a Japanese cue in a script written in words needs
the screens. The notes prompt names both languages. Traditional Chinese (Taiwan) is the home target
and has no row. Every row is experimental: the measurements in `docs/mixed-multilang-evidence.md`
counted what the checks refused, and no reader of any target has judged the result.
"""

from __future__ import annotations

from dataclasses import replace
from types import MappingProxyType

from backend.core.ja_routes import ROUTES as JA_ROUTES
from backend.core.target_routes import TargetRoute

NOTES_FILE = "summarize_map_ja_en_to.md"


def _mixed(route: TargetRoute) -> TargetRoute:
    return replace(route, experimental=True, notes=replace(route.notes, file=NOTES_FILE))


ROUTES = MappingProxyType({code: _mixed(route) for code, route in JA_ROUTES.items()})
