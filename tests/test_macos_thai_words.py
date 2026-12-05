"""Thai word ends from the library macOS ships. Only a Mac can answer for it."""

from __future__ import annotations

import sys

import pytest

from backend.core.thai_words import word_ends


@pytest.mark.skipif(sys.platform != "darwin", reason="asks the system library of macOS")
def test_the_mac_dictionary_knows_where_thai_words_end() -> None:
    park, public, near = "สวน", "สาธารณะ", "ใกล้"
    ends = word_ends(f"{park}{public}{near}")

    assert ends is not None
    assert {len(park), len(park + public)} <= ends
    assert not ends & set(range(len(park) + 1, len(park + public)))
