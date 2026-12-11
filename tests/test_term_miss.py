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


ORDINARY_ENGLISH = (
    "We started with Dee and moved on after lunch.",
    "She stood behind the counter the whole time.",
    "Check the logs before the build runs and before them too.",
    "The script garbles English text when the locale is wrong.",
    "Switching to the Chinese line of the table fixes it.",
    "That was done a long time ago, so what decides the order?",
    "He walked with a dog down the hill.",
    "It behaves the same in the browser and in the app.",
    "Click the link below and then pick a lightmap from the list.",
    "The engine was dead and the game was over.",
    "Level headed people design with care.",
    "A meta level knight move is rare.",
)
TERMS = ("Waddle Dee", "Behavior tree", "King Dedede", "Game Engine", "Click Link")


def test_ordinary_english_lines_are_not_taken_for_a_misheard_term() -> None:
    hits = [
        (term, stretch)
        for line in ORDINARY_ENGLISH
        for term in TERMS
        for stretch in misheard(term, pattern(term), line)
    ]
    assert hits == []


@pytest.mark.parametrize(
    ("term", "source"),
    [
        ("Waddle Dee", "and waldo d said it"),
        ("Waddle Dee", "Wado D and Waldo D"),
        ("King Dedede", "King Didit arrives"),
        ("King Dedede", "and king dedeat said no"),
    ],
)
def test_a_cut_or_misspelt_name_is_still_found_in_any_case(term: str, source: str) -> None:
    assert misheard(term, pattern(term), source)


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


GAME_ZH = ("材質球", "遊戲引擎", "碰撞體", "關卡設計", "你的名字", "渲染管線")
GAME_JA = ("コライダー", "物理エンジン", "デデデ大王", "シェーダー", "レベルデザイン", "メタナイト")
GAME_EN = ("Unity", "Shader", "Collider", "Level Design", "Game Engine", "Meta Knight")


@pytest.mark.parametrize(
    ("listed", "line"),
    [
        (GAME_ZH, "材質編輯器可以調整顏色。"),
        (GAME_ZH, "這套遊戲開發引擎很好用。"),
        (GAME_ZH, "碰撞檢測是最容易出錯的部分。"),
        (GAME_ZH, "這種關卡式的設計很少見。"),
        (GAME_ZH, "雲端 LLM 會收到你的逐字稿。"),
        (GAME_ZH, "這張材質貼圖的解析度太低了。"),
        (GAME_JA, "ドライバーを更新してください。"),
        (GAME_JA, "音声認識エンジンを使います。"),
        (GAME_JA, "デデデ城の中は意外と広いです。"),
        (GAME_JA, "レベルデザイナーは大変です。"),
        (GAME_JA, "メタルナイトは別の作品の敵です。"),
        (GAME_JA, "よりリアルに見えます。"),
        (GAME_JA, "このエンジンは速い。"),
        (JA, "德德德大王が来た"),
        (GAME_EN, "Shaders are small programs."),
        (GAME_EN, "Colliders should be simple."),
        (GAME_EN, "Level Designers work with artists."),
        (GAME_EN, "Game Engines are a big topic."),
        (GAME_EN, "Meta Knights and Metal Knights differ."),
    ],
)
def test_a_stretch_cut_from_a_longer_word_or_a_longer_form_of_the_term_is_not_a_miss(
    listed: tuple[str, ...], line: str
) -> None:
    assert misses(line, listed) == ()


@pytest.mark.parametrize(
    ("listed", "line", "found"),
    [
        (GAME_ZH, "碰撞器的形狀要簡單。", [("碰撞器", "碰撞體")]),
        (GAME_ZH, "渲染管道很重要。", [("渲染管道", "渲染管線")]),
        (ZH, "他看到德德大王了。", [("德德大王", "帝帝帝大王")]),
        (ZH, "這位帝帝大王", [("帝帝大王", "帝帝帝大王")]),
        (GAME_EN, "Unit tests come first.", [("Unit", "Unity")]),
    ],
)
def test_a_whole_word_look_alike_is_still_a_miss(
    listed: tuple[str, ...], line: str, found: list[tuple[str, str]]
) -> None:
    assert [(m.wrong, m.wanted) for m in misses(line, listed)] == found


@pytest.mark.parametrize(
    "source",
    ["それはあなたの本", "私があなたに会う", "本をあなたに渡す", "これもあなた次第"],
)
def test_a_japanese_particle_does_not_make_a_word_a_look_alike_of_a_term(source: str) -> None:
    assert misheard("ひなた", pattern("ひなた"), source) == ()


@pytest.mark.parametrize(
    ("term", "line", "fixed"),
    [
        ("となりのトトロ", "になりのトトロ", "となりのトトロ"),
        ("でんぱ組", "にんぱ組が好き", "でんぱ組が好き"),
        ("ぽよぽよ", "ぽよぽもが好き", "ぽよぽもが好き"),
        ("ひなた", "になたが来た", "ひなたが来た"),
    ],
)
def test_a_japanese_particle_beside_a_look_alike_is_not_part_of_the_correction(
    term: str, line: str, fixed: str
) -> None:
    assert corrected(line, misses(line, [term])) == fixed
