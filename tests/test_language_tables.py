"""The language tables of the four READMEs and their guides say what the app's tables say."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from backend.core.source_langs import SOURCES
from scripts import language_tables
from scripts.language_tables import BEGIN, END, GUIDES, WORDS, block, guide_block, stale, write

ROOT = Path(__file__).resolve().parents[1]


def _copy_readmes(tmp_path: Path) -> Path:
    (tmp_path / "docs").mkdir()
    for page in [*WORDS, *GUIDES.values()]:
        shutil.copy(ROOT / page, tmp_path / page)
    return tmp_path


def _rows(readme: str) -> dict[str, str]:
    """The table of the README block: subtitle languages by video language name."""
    tables = block(readme).split("\n\n")
    rows = tables[1].splitlines()[2:]
    return {row.split(" | ")[0].strip("| "): row.split(" | ")[1].strip("| ") for row in rows}


def test_every_readme_lists_the_languages_the_app_has() -> None:
    assert stale() == [], "run `uv run python scripts/language_tables.py --write`"


def test_a_readme_edited_by_hand_is_caught_and_rewritten(tmp_path: Path) -> None:
    root = _copy_readmes(tmp_path)
    path = root / "README.ja.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("試験的**：日本語", "対応**：日本語", 1), encoding="utf-8")
    assert stale(root) == ["README.ja.md"]
    assert write(root) == ["README.ja.md"]
    assert stale(root) == []
    assert path.read_text(encoding="utf-8") == text


def test_a_guide_edited_by_hand_is_caught_and_rewritten(tmp_path: Path) -> None:
    root = _copy_readmes(tmp_path)
    path = root / "docs/GUIDE.zh-TW.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("| `th` | 泰文 |\n", "", 1), encoding="utf-8")
    assert stale(root) == ["docs/GUIDE.zh-TW.md"]
    assert write(root) == ["docs/GUIDE.zh-TW.md"]
    assert path.read_text(encoding="utf-8") == text


def test_each_video_language_lists_exactly_its_targets() -> None:
    words = WORDS["README.md"]
    rows = _rows("README.md")
    for source in SOURCES.values():
        cell = rows[words.sources[source.code]]
        for target in source.supported_targets():
            label = words.experimental if source.experimental(target) else words.supported
            part = next(p for p in cell.split("<br>") if p.startswith(f"**{label}**"))
            assert words.targets[target.code] in part.split(": ", 1)[1].split(", ")
        listed = sum(len(p.split(": ", 1)[1].split(", ")) for p in cell.split("<br>"))
        assert listed == len(source.supported_targets())


def test_only_the_mixed_talk_needs_more_than_the_profile() -> None:
    lines = guide_block("README.md").split("\n\n")[1].splitlines()[2:]
    needs = {line.split(" | ")[1].strip("`"): line.split(" | ")[3].strip("| ") for line in lines}
    assert set(needs) == set(SOURCES)
    assert "GPU" in needs["ja+en"] and "Qwen3-ASR" in needs["ja+en"]
    assert {needs[code] for code in ("en", "ja", "zh")} == {"Nothing extra"}


def test_a_language_with_no_words_stops_the_script(monkeypatch: pytest.MonkeyPatch) -> None:
    targets = dict(WORDS["README.md"].targets)
    del targets["th"]
    words = replace(WORDS["README.md"], targets=targets)
    monkeypatch.setattr(language_tables, "WORDS", {**WORDS, "README.md": words})
    with pytest.raises(language_tables.MissingWords, match="'th'"):
        block("README.md")


def test_markers_that_are_missing_are_an_error(tmp_path: Path) -> None:
    root = _copy_readmes(tmp_path)
    path = root / "README.md"
    path.write_text(path.read_text(encoding="utf-8").replace(END, ""), encoding="utf-8")
    with pytest.raises(ValueError, match="README.md"):
        stale(root)
    assert BEGIN in path.read_text(encoding="utf-8")
