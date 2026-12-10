"""What counts as a wrong rendering of a listed term in a translation, and in the talk."""

from __future__ import annotations

import pytest

from backend.core.term_miss import copied, corrected, misheard, misses, pattern

ZH = ("帝帝帝大王", "瓦豆魯迪", "魅塔騎士")
JA = ("デデデ大王", "ワドルディ", "メタナイト")
EN = ("King Dedede", "Waddle Dee", "Meta Knight")


@pytest.mark.parametrize(
    ("listed", "line", "found"),
    [
        (ZH, "德德大王來了", [("德德大王", "帝帝帝大王")]),
        (ZH, "帝帝大王說好", [("帝帝大王", "帝帝帝大王")]),
        (ZH, "德德德大王", [("德德德大王", "帝帝帝大王")]),
        (ZH, "我說德德大王很壞", [("德德大王", "帝帝帝大王")]),
        (ZH, "帝帝帝大王和德德大王", [("德德大王", "帝帝帝大王")]),
        (ZH, "德德大王！德德大王！", [("德德大王", "帝帝帝大王"), ("德德大王", "帝帝帝大王")]),
        (ZH, "梅塔騎士出現了", [("梅塔騎士", "魅塔騎士")]),
        (ZH, "瓦豆魯笛在哪", [("瓦豆魯笛", "瓦豆魯迪")]),
        (JA, "デデ大王が来た", [("デデ大王", "デデデ大王")]),
        (JA, "ワドルデイだ", [("ワドルデイ", "ワドルディ")]),
        (EN, "Waldo D runs.", [("Waldo D", "Waddle Dee")]),
        (EN, "Look, Wado D!", [("Wado D", "Waddle Dee")]),
        (EN, "King Dedee is back", [("King Dedee", "King Dedede")]),
        (EN, "It is Meta Night.", [("Meta Night", "Meta Knight")]),
    ],
)
def test_a_stretch_that_looks_like_a_listed_translation_is_a_miss(
    listed: tuple[str, ...], line: str, found: list[tuple[str, str]]
) -> None:
    assert [(m.wrong, m.wanted) for m in misses(line, listed)] == found


@pytest.mark.parametrize(
    ("listed", "line"),
    [
        (ZH, "魔王來了"),
        (ZH, "國王很好"),
        (ZH, "大王來了"),
        (ZH, "王子在城堡裡"),
        (ZH, "邪惡大王的城堡"),
        (ZH, "帝帝帝大王來了"),
        (ZH, "兩名騎士站著"),
        (ZH, "騎士團出發"),
        (ZH, "瓦片掉下來"),
        (ZH, "大大王"),
        (JA, "大王様が来た"),
        (JA, "魔王だ"),
        (JA, "王子さま"),
        (EN, "the king decided to go"),
        (EN, "King decided to go"),
        (EN, "a metal knight"),
        (EN, "they waddle along"),
        (EN, "Dee said so"),
        (EN, "King Dedede is back"),
        (EN, "king dedede is back"),
    ],
)
def test_ordinary_words_and_the_listed_translation_are_not_misses(
    listed: tuple[str, ...], line: str
) -> None:
    assert misses(line, listed) == ()


def test_a_listed_translation_of_another_entry_is_kept() -> None:
    assert misses("德德德大王來了", (*ZH, "德德德大王")) == ()
    assert misses("德德大王來了", (*ZH, "德德大王")) == ()
    assert [m.wrong for m in misses("德德大王和帝帝大王", (*ZH, "德德大王"))] == ["帝帝大王"]


def test_each_miss_is_replaced_by_its_listed_translation_and_nothing_else() -> None:
    line = "帝帝帝大王說，德德大王不是他。"
    assert corrected(line, misses(line, ZH)) == "帝帝帝大王說，帝帝帝大王不是他。"
    line = "Waldo D and King Dedee left."
    assert corrected(line, misses(line, EN)) == "Waddle Dee and King Dedede left."


@pytest.mark.parametrize(
    ("term", "source", "count"),
    [
        ("King Dedede", "and king dedeat said no", 1),
        ("King Dedede", "King Dedede and king dedeat", 1),
        ("Waddle Dee", "Waldo D is here", 1),
        ("Waddle Dee", "Wado D and waldo d", 2),
        ("Waddle Dee", "the waddle", 0),
        ("King Dedede", "the queen said no", 0),
        ("Kirby", "kirbie", 0),
        ("帝帝帝大王", "德德大王來了", 1),
    ],
)
def test_the_talk_is_searched_for_what_speech_recognition_made_of_a_term(
    term: str, source: str, count: int
) -> None:
    assert len(misheard(term, pattern(term), source)) == count


def test_a_spelling_the_translation_kept_from_the_talk_is_a_miss() -> None:
    def kept(line: str, term: str, source: str, wanted: str) -> list[tuple[str, str]]:
        return [(m.wrong, m.wanted) for m in copied(line, term, pattern(term), source, wanted)]

    dee = ("Waddle Dee", "and Waldo D follows")
    assert kept("而 Waldo D 跟著", *dee, "瓦豆魯迪") == [("Waldo D", "瓦豆魯迪")]
    assert kept("而瓦豆魯迪跟著", *dee, "瓦豆魯迪") == []
    assert kept("Waddle Dee 來了", "Waddle Dee", "Waddle Dee is here", "瓦豆魯迪") == [
        ("Waddle Dee", "瓦豆魯迪")
    ]
    assert kept("Kirby 來了", "Kirby", "Kirby is here", "Kirby") == []
    line = "他請 Kirby 輔助，而 Waldo D 則跟著"
    found = copied(line, "Waddle Dee", pattern("Waddle Dee"), dee[1], "瓦豆魯迪")
    assert corrected(line, found) == "他請 Kirby 輔助，而瓦豆魯迪則跟著"
    baked = copied("Wado D 烘焙了", "Waddle Dee", pattern("Waddle Dee"), "Wado D baked", "瓦豆魯迪")
    assert corrected("Wado D 烘焙了", baked) == "瓦豆魯迪烘焙了"
    assert kept("デデデ大王が来た", "デデデ大王", "デデデ大王が来た", "帝帝帝大王") == [
        ("デデデ大王", "帝帝帝大王")
    ]
