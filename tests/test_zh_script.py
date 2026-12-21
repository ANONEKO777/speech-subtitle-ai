"""The Traditional characters of a Chinese talk: speech that is already Traditional passes
unchanged, Simplified speech is converted, and both can stand in one talk. Every sentence here was
written for these tests."""

from __future__ import annotations

import itertools
import random

import pytest

from backend.core.translate import GlossaryEntry
from backend.core.zh_script import traditional
from backend.manager.resolve import Request, _glossary  # pyright: ignore[reportPrivateUsage]

TRADITIONAL = (
    "滑鼠游標停在設定按鈕上面",
    "鄰居家的小狗一出門就開始叫",
    "新口味一出現客人都排起隊來",
    "考試時間請勿干擾旁邊的同學",
    "老師從來不干涉我們的社團",
    "范老師和余太太約在圖書館見面",
    "涂老師和于醫生約在圖書館見面",
    "游小姐和朴教授一起去看展覽",
    "我姓郁，他姓涂",
    "游泳課改到星期三下午進行",
    "爸爸把鬧鐘裡的電池換掉了",
    "這裏的公園晚上很安靜",
    "后里的花農種了許多百合",
    "櫃台旁邊擺著一臺飲水機",
    "阿嬤說冬瓜茶要先放涼",
    "馬路上的儀表板顯示氣溫",
    "萬一下雨就改在室內舉行",
)
NOTHING_TELLS = (
    "范先生和余小姐一起出游",
    "他一出生就住在台中",
    "一斗米只要三千元",
)
SIMPLIFIED = (
    ("新口味一出现客人就开始排队", "新口味一出現客人就開始排隊"),
    ("产品一出来我们就买了两个", "產品一出來我們就買了兩個"),
    ("请不要在考试时干扰旁边的同学", "請不要在考試時干擾旁邊的同學"),
    ("老师从来不干预社团的决定", "老師從來不干預社團的決定"),
    ("游标停在设置按钮上面", "游標停在設置按鈕上面"),
    ("范老师和余太太约在图书馆见面", "范老師和余太太約在圖書館見面"),
    ("请把这个规范先生效再说", "請把這個規範先生效再說"),
    ("其余小姐们都回家了", "其餘小姐們都回家了"),
    ("阿姨正在阳台晒衣服", "阿姨正在陽台曬衣服"),
    ("这里的面条很干净也很便宜", "這裡的麵條很乾淨也很便宜"),
    ("仪表板上的灯亮了", "儀表板上的燈亮了"),
)


def convert(text: str) -> str:
    return "".join(traditional([text]))


def talks(seed: int, count: int) -> list[str]:
    """Invented talks that mix the sentences above in both scripts, with and without marks."""
    pool = [*TRADITIONAL, *NOTHING_TELLS, *(said for said, _ in SIMPLIFIED)]
    rng = random.Random(seed)
    return [
        "".join(
            sentence + rng.choice(("，", "。", "", " "))
            for sentence in rng.sample(pool, rng.randint(1, 6))
        )
        for _ in range(count)
    ]


@pytest.mark.parametrize("said", [*TRADITIONAL, *NOTHING_TELLS])
def test_traditional_speech_passes_unchanged(said: str) -> None:
    assert convert(said) == said


def test_a_whole_traditional_talk_passes_unchanged_however_its_sentences_are_ordered() -> None:
    rng = random.Random(3)
    pool = [*TRADITIONAL, *NOTHING_TELLS]
    for _ in range(200):
        talk = rng.choice(("，", "。", "")).join(rng.sample(pool, len(pool)))
        assert convert(talk) == talk


@pytest.mark.parametrize(("said", "written"), SIMPLIFIED)
def test_simplified_speech_is_converted_without_the_phrase_errors(said: str, written: str) -> None:
    assert convert(said) == written


@pytest.mark.parametrize(
    ("first", "second"),
    list(itertools.permutations(range(0, len(SIMPLIFIED), 2), 2)),
)
def test_a_traditional_sentence_stays_as_it_was_beside_simplified_ones(
    first: int, second: int
) -> None:
    kept = TRADITIONAL[second % len(TRADITIONAL)]
    talk = f"{SIMPLIFIED[first][0]}。{kept}。{SIMPLIFIED[second][0]}"
    assert convert(talk) == f"{SIMPLIFIED[first][1]}。{kept}。{SIMPLIFIED[second][1]}"


@pytest.mark.parametrize(
    ("said", "written"),
    [
        ("请看旁邊的游標", "請看旁邊的游標"),
        ("这个功能一出現就會提醒", "這個功能一出現就會提醒"),
        ("这里現在很干净", "這裡現在很乾淨"),
    ],
)
def test_a_sentence_written_in_both_scripts_ends_in_one(said: str, written: str) -> None:
    assert convert(said) == written


@pytest.mark.parametrize(
    ("said", "written"),
    [
        ("涂先生说我们的老师来了", "涂先生說我們的老師來了"),
        ("我姓涂，我们都很高兴", "我姓涂，我們都很高興"),
        ("游小姐请我们吃饭", "游小姐請我們吃飯"),
        ("于医生说我们可以回家了", "于醫生說我們可以回家了"),
        ("朴教授来了，我们都很开心", "朴教授來了，我們都很開心"),
        ("郁博士说我们要小心", "郁博士說我們要小心"),
        ("这里涂了颜色，那里关于他的事我们不说", "這裡塗了顏色，那裡關於他的事我們不說"),
        ("糊涂老师说我们错了", "糊塗老師說我們錯了"),
        ("导游小姐带我们去旅游", "導遊小姐帶我們去旅遊"),
        ("忧郁先生说我们太吵", "憂鬱先生說我們太吵"),
        ("关于先生的事我们不知道", "關於先生的事我們不知道"),
    ],
)
def test_a_surname_before_a_title_keeps_its_character_and_the_same_words_are_converted(
    said: str, written: str
) -> None:
    assert convert(said) == written


@pytest.mark.parametrize(
    ("said", "written"),
    [
        ("我们看到老百姓游行", "我們看到老百姓遊行"),
        ("我们看到老百姓于是走了", "我們看到老百姓於是走了"),
        ("我们看到老百姓郁闷", "我們看到老百姓鬱悶"),
        ("我们看到大姓朴素", "我們看到大姓樸素"),
        ("我们看到小姓于是走了", "我們看到小姓於是走了"),
        ("我们看到异姓游行", "我們看到異姓遊行"),
        ("我们看到万姓于是走了", "我們看到萬姓於是走了"),
        ("我们玩百家姓游戏", "我們玩百家姓遊戲"),
        ("我们问您贵姓，我姓游", "我們問您貴姓，我姓游"),
        ("我们问免贵姓郁", "我們問免貴姓郁"),
        ("敝姓于，请多关照我们", "敝姓于，請多關照我們"),
        ("你贵姓范吗，我们想知道", "你貴姓范嗎，我們想知道"),
        ("他姓游，我们都认识", "他姓游，我們都認識"),
        ("我和他同姓余，我们很熟", "我和他同姓余，我們很熟"),
        ("她改姓于了，我们都知道", "她改姓于了，我們都知道"),
        ("我家姓余，我们都很高兴", "我家姓余，我們都很高興"),
        ("她随母姓游，我们都认识", "她隨母姓游，我們都認識"),
        ("他姓涂的我们都认识", "他姓涂的我們都認識"),
        ("她复姓欧阳，我们都认识", "她複姓歐陽，我們都認識"),
    ],
)
def test_xing_keeps_a_surname_after_it_unless_it_only_ends_a_noun(said: str, written: str) -> None:
    assert convert(said) == written


@pytest.mark.parametrize(
    ("said", "written"),
    [
        ("春游同学们都很开心", "春遊同學們都很開心"),
        ("郊游老师说我们可以走了", "郊遊老師說我們可以走了"),
        ("秋游同学们都很开心", "秋遊同學們都很開心"),
        ("冬游同学们都很开心", "冬遊同學們都很開心"),
        ("同游同学们都很开心", "同遊同學們都很開心"),
        ("云游先生说我们可以走了", "雲遊先生說我們可以走了"),
        ("梦游老师说我们可以走了", "夢遊老師說我們可以走了"),
        ("远游同学们都很开心", "遠遊同學們都很開心"),
        ("水游老师说我们可以走了", "水游老師說我們可以走了"),
    ],
)
def test_a_trip_word_before_a_title_is_converted_and_a_surname_is_kept(
    said: str, written: str
) -> None:
    assert convert(said) == written


def test_converting_twice_changes_nothing_more() -> None:
    for talk in talks(11, 600):
        once = convert(talk)
        assert convert(once) == once, talk


def test_a_talk_cut_into_pieces_is_converted_as_the_whole_and_each_piece_keeps_its_length() -> None:
    rng = random.Random(5)
    for talk in talks(23, 200):
        cuts = sorted(rng.sample(range(len(talk) + 1), min(len(talk), 6)))
        pieces = [talk[a:b] for a, b in itertools.pairwise([0, *cuts, len(talk)])]
        converted = traditional(pieces)
        assert [len(piece) for piece in converted] == [len(piece) for piece in pieces]
        assert "".join(converted) == convert(talk)


def terms(typed: str) -> list[str]:
    entries = _glossary(Request(source_lang="zh", glossary=(GlossaryEntry(typed, "x"),)))
    return [entry.term for entry in entries if entry.zh == "x"]


@pytest.mark.parametrize(
    ("typed", "recognised"),
    [
        ("游標", "鼠标游标停在这里"),
        ("干擾", "请不要干扰我们"),
        ("一出門", "小狗一出门就开始叫"),
        ("裏面", "盒子里面还有东西"),
        ("游标", "鼠标游标停在这里"),
        ("游客", "这个周末游客很多"),
        ("面条", "这家的面条很好吃"),
        ("范老師", "范老师今天请假了"),
        ("游標", "滑鼠游標停在這裡"),
    ],
)
def test_a_typed_term_is_found_in_the_converted_talk(typed: str, recognised: str) -> None:
    said = convert(recognised)
    assert any(term in said for term in terms(typed)), (terms(typed), said)


@pytest.mark.parametrize("typed", ["游標", "干擾", "萬一出錯", "范老師"])
def test_a_term_typed_in_traditional_is_not_rewritten(typed: str) -> None:
    assert terms(typed) == [typed]
