"""The font a burned-in subtitle is written in, for every spoken language and every translation.

Every sentence below is invented. libass falls back to some other font for a glyph the named one
lacks, which draws a Vietnamese word half in one font and half in another, so each language names a
font of its own that draws its text.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable
from pathlib import Path

import pytest

from backend.core.fonts import (
    FontMissing,
    burn_font,
    fonts_for,
    target_font,
    windows_coverage,
)
from backend.core.languages import DEFAULT_FONT, LANGUAGES
from backend.core.languages import get as get_language
from backend.core.model import Cue
from backend.core.source_langs import SOURCES

SPOKEN = {
    "en": "The quick brown fox – “jumps” over it…",
    "ja": "これはテストです。漢字とカタカナ、ひらがな。",
    "zh": "這是一個簡短的測試句子，軟體開發者覺得很方便。",
}
SPOKEN["ja+en"] = SPOKEN["ja"]
CUE_LANG = {"en": "en", "ja": "ja", "ja+en": "ja", "zh": "zh"}

TRANSLATED = {
    "zh-TW": "這是一個簡短的測試句子，軟體開發者覺得很方便。",
    "zh-CN": "这是一个简短的测试句子，软件开发者觉得很方便。",
    "en": "A quick brown fox jumps over the lazy dog – “nice”…",
    "ja": "これはテストです。漢字とカタカナとひらがなを使います。",
    "ko": "이것은 짧은 시험 문장입니다.",
    "es": "¿Cómo estás? Mañana será mejor, señor.",
    "fr": "Où est l'école ? Ça va très bien, à bientôt, œuvre.",
    "de": "Grüße aus Köln: Straße, Äpfel, Übung.",
    "pt": "Não há ação, coração nem avô.",
    "it": "Perché è già così, città.",
    "ru": "Это короткое тестовое предложение.",
    "vi": "Tiếng Việt có nhiều dấu: Nguyễn, ướt, ượng, ẫm, ể, ỳ.",
    "th": "นี่คือประโยคทดสอบสั้น ๆ ที่มีวรรณยุกต์ เช่น ก๊ก ผู้ปี ที่ นั้น",
    "id": "Ini adalah kalimat uji yang singkat.",
}

TARGET_FONTS = {
    "zh-TW": (DEFAULT_FONT,),
    "zh-CN": (DEFAULT_FONT,),
    "en": (DEFAULT_FONT,),
    "ja": (DEFAULT_FONT,),
    "ko": ("Malgun Gothic",),
    "es": (DEFAULT_FONT,),
    "fr": (DEFAULT_FONT,),
    "de": (DEFAULT_FONT,),
    "pt": (DEFAULT_FONT,),
    "it": (DEFAULT_FONT,),
    "ru": ("Arial",),
    "vi": ("Arial", "Segoe UI", "Tahoma"),
    "th": ("Leelawadee UI", "Tahoma"),
    "id": (DEFAULT_FONT,),
}
"""The families of each translation language, best first, as the app names them on Windows. The
default font, Microsoft JhengHei, draws Chinese, Japanese and the Latin letters of Western
languages, but has no Thai and lacks some Vietnamese letters (ư, ấ, ễ, ệ, ớ, ợ, ỳ)."""


def installed(
    **missing: set[str],
) -> Callable[[Iterable[str]], Callable[[str], tuple[Path, set[str]] | None]]:
    """A font lookup in which each named family is installed and lacks the characters given."""

    def lookup(chars: Iterable[str]) -> Callable[[str], tuple[Path, set[str]] | None]:
        wanted = set(chars)

        def find(family: str) -> tuple[Path, set[str]] | None:
            key = family.replace(" ", "_")
            if key not in missing:
                return None
            return Path(family), wanted & missing[key]

        return find

    return lookup


def cue(spoken: str, translated: str, lang: str = "en") -> list[Cue]:
    return [Cue(1, 0, 1500, spoken, translated, lang)]


def test_every_language_the_app_translates_into_is_pinned() -> None:
    assert set(TARGET_FONTS) == set(LANGUAGES)


@pytest.mark.parametrize("code", sorted(TARGET_FONTS))
def test_a_language_names_the_families_it_is_burned_in(code: str) -> None:
    assert get_language(code).fonts == TARGET_FONTS[code]


def test_the_thai_and_vietnamese_fonts_of_a_mac_and_linux_are_the_ones_that_have_the_letters() -> (
    None
):
    assert fonts_for(TARGET_FONTS["th"], "darwin") == ("Thonburi", "Tahoma")
    assert fonts_for(TARGET_FONTS["th"], "linux")[:3] == ("Noto Sans Thai", "Loma", "Garuda")
    assert fonts_for(TARGET_FONTS["vi"], "linux")[:3] == ("Liberation Sans", "Arimo", "DejaVu Sans")


def test_vietnamese_is_burned_in_a_font_that_has_every_letter_the_default_lacks() -> None:
    lacking = {"ư", "ấ", "ễ", "ệ", "ớ", "ợ", "ỳ"}
    lookup = installed(Microsoft_JhengHei=lacking, Arial=set(), Segoe_UI=set(), Tahoma=set())

    chosen = target_font(cue("Hello", TRANSLATED["vi"]), get_language("vi"), lookup)

    assert chosen == "Arial"


def test_thai_is_burned_in_the_thai_font_not_in_the_default_one() -> None:
    lookup = installed(Microsoft_JhengHei=set(TRANSLATED["th"]), Leelawadee_UI=set(), Tahoma=set())

    chosen = target_font(cue("Hello", TRANSLATED["th"]), get_language("th"), lookup)

    assert chosen == "Leelawadee UI"


def test_a_computer_with_no_thai_font_is_told_so_instead_of_burning_empty_boxes() -> None:
    lookup = installed(Microsoft_JhengHei=set(TRANSLATED["th"]))

    with pytest.raises(FontMissing):
        target_font(cue("Hello", TRANSLATED["th"]), get_language("th"), lookup)


@pytest.mark.skipif(sys.platform != "win32", reason="reads the fonts of this Windows PC")
@pytest.mark.parametrize("source", sorted(SOURCES))
def test_this_pc_draws_every_character_of_every_burned_subtitle(source: str) -> None:
    for lang in SOURCES[source].supported_targets():
        cues = cue(SPOKEN[source], TRANSLATED[lang.code], CUE_LANG[source])
        screen = SOURCES[source].toward(lang).screen
        pairs = (
            (burn_font(cues), SPOKEN[source]),
            (
                target_font(cues, lang, wanted=screen.fonts if screen else ()),
                TRANSLATED[lang.code],
            ),
        )
        for font, text in pairs:
            found = windows_coverage({c for c in text if not c.isspace()})(font)
            if found is None:
                pytest.skip(f"{font} is not installed on this PC")
            assert not found[1], f"{source} into {lang.code}: {font} lacks {sorted(found[1])}"
