"""A job that names no target takes the default of the language spoken in the video."""

from __future__ import annotations

import pytest

from backend.api.jobs import JobBody
from backend.core.jobs import JobOptions
from backend.core.languages import LANGUAGES
from backend.core.pipeline import Settings
from backend.core.source_langs import SOURCES, default_target
from backend.manager.resolve import Request

EXISTING = ("en", "ja", "ja+en")


@pytest.mark.parametrize("source", EXISTING)
def test_the_english_and_japanese_sources_still_default_to_traditional_chinese(
    source: str,
) -> None:
    assert default_target(source) == "zh-TW"
    assert Request(source_lang=source).target_lang == "zh-TW"
    assert JobBody(source_lang=source).options().target_lang == "zh-TW"
    assert (
        JobOptions("whispercpp", "m", None, False, (), False, 10, source_lang=source).target_lang
        == "zh-TW"
    )
    assert Settings("e", "a", "v", "l", source_lang=source).target_lang == "zh-TW"


@pytest.mark.parametrize("source", list(SOURCES))
def test_every_source_can_translate_into_its_default_and_has_a_row_for_every_target(
    source: str,
) -> None:
    row = SOURCES[source]
    assert row.supports(LANGUAGES[default_target(source)])
    for target in row.supported_targets():
        if row.targets is not None and target.code != row.home:
            assert target.code in row.routes, f"{source} has no route for {target.code}"


def test_a_target_that_is_named_is_kept() -> None:
    assert Request(source_lang="en", target_lang="ja").target_lang == "ja"
    assert JobBody(source_lang="ja", target_lang="ko").options().target_lang == "ko"
