"""Taiwan says 早安 for the greeting the model writes as 早上好. The same characters also mean
"it is good in the morning" or open "this morning was very ...", so only a greeting that names the
people greeted is rewritten. A missed greeting is fine, a changed meaning is not."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace

import pytest

from backend.core import translate
from backend.core.languages import get
from backend.core.model import Cue
from backend.core.source_langs import SOURCES
from backend.core.translate import BatchRequest, parse_reply, sentence_units
from backend.core.zh_tw import taiwan_terms
from backend.llm.client import Message

GREETINGS = [
    ("大家早上好。", "大家早安。"),
    ("大家早上好", "大家早安"),
    ("各位早上好，今天要談談", "各位早安，今天要談談"),
    ("各位早上好，我是主持人。", "各位早安，我是主持人。"),
    ("各位來賓早上好！", "各位來賓早安！"),
    ("同學們早上好。", "同學們早安。"),
    ("各位，早上好。", "各位，早安。"),
    ("嗨，大家早上好。", "嗨，大家早安。"),
    ("好，各位早上好，", "好，各位早安，"),
    ("歡迎。大家早上好。", "歡迎。大家早安。"),
    ("早上好，大家好。", "早安，大家好。"),
    ("早上好，各位。", "早安，各位。"),
    ("早上好大家。", "早安大家。"),
    ("早上好各位，歡迎光臨。", "早安各位，歡迎光臨。"),
    ("早上好大家好", "早安大家好"),
    ("[[3]]各位早上好[[4]]今天很高興。", "[[3]]各位早安[[4]]今天很高興。"),
]

OTHER_MEANINGS = [
    "早上好冷。",
    "早上好像下過雨。",
    "早上好多人在排隊。",
    "早上好好休息。",
    "早上好不容易才出門。",
    "早上好大的雨。",
    "早上好熱，記得喝水。",
    "今天早上好忙。",
    "他早上好，下午就不舒服了。",
    "訊號早上好。",
    "早上好，下午差。",
    "今天早上好大家具都送到了。",
    "吃早餐對早上好。",
    # Nobody is named, so "morning is good" and a greeting read the same.
    "早上好",
    "早上好。",
    "早上好！",
    "嗨，早上好。",
    "跑步是早上好，還是晚上好？",
    "早上好，還是晚上好？",
    "早上好？晚上好？",
    "早上好嗎？",
    "早上好。晚上不好。",
    "比起晚上，早上好。",
    "要說什麼時候讀書，早上好。",
    "早上好，傍晚差。",
    "早上好，晚間差。",
    "早上好，夜裡差。",
    "早上好，因為空氣清新。",
    "吃藥的話，早上好。",
    "澆水的時間，早上好、傍晚也行。",
    "早上好、中午好、晚上好",
    "早上好早上好早上好！",
    "早上好，早上好，我的朋友",
    "《早上好》",
    "他唱了〈早上好〉。",
    "歌名叫「早上好」。",
    "中文的「早上好」念作 zǎoshang hǎo。",
    "早上好~早上好~",
    "早上好 冷。",
    "早上好\n冷。",
    "早上好——冷清得很。",
    "早上好…冷。",
    "早上好.5",
    "今天早上好。",
    "昨天早上好。",
    "星期一早上好。",
    "訊號，早上好。",
    "天氣早上好。",
    "身體狀況：早上好。",
    "他的狀態（早上好）",
    "王小明早上好。",
    "媽媽早上好。",
    "老師早上好。",
    "早上好，媽媽。",
    "早上好呢。",
    "早上好啦。",
    "早上好喔，各位",
    "早上好耶！",
    "Good morning 早上好",
    "早上好棒。",
    # The people are named, and something else still makes it a statement.
    "對大家早上好。",
    "這對各位早上好。",
    "比起晚上，大家早上好。",
    "他的同學們早上好。",
    "大家早上好嗎？",
    "大家早上好？",
    "大家早上好多了。",
    "大家早上好像很忙。",
    "各位早上好冷。",
    "大家早上好，下午就累了。",
    "大家早上好，晚上不行。",
    "各位早上好。夜裡就不行了。",
    "早上好，大家，中午再說。",
    "早上好，大家都這麼說。",
    "早上好大家庭。",
    "運動的話，早上好，大家都知道。",
    "大家早上好，白天就累了。",
    "大家早上好，黃昏才忙。",
    "各位早上好，下班就不行了。",
    "大家早上好，凌晨才睡。",
    "各位早上好，日落以後就差。",
    "大家早上好，傍晚就累了。",
    "各位早上好，中午就不行了。",
    "大家早上好，下午就累了。",
    "大家早上好，午後才忙。",
    "各位早上好，十二點以後就差。",
    "大家早上好，黎明前才睡。",
    "各位早上好，清晨更忙。",
]


@pytest.mark.parametrize(("said", "taiwan"), GREETINGS)
def test_the_greeting_is_written_as_taiwan_says_it(said: str, taiwan: str) -> None:
    assert taiwan_terms(said) == taiwan


@pytest.mark.parametrize("said", OTHER_MEANINGS)
def test_what_may_mean_something_else_stays_as_written(said: str) -> None:
    assert taiwan_terms(said) == said


def test_only_traditional_chinese_for_taiwan_rewrites_it() -> None:
    assert get("zh-TW").terms_from("ja", "大家早上好。") == "大家早安。"
    assert get("zh-TW").terms_from("en", "大家早上好。") == "大家早安。"
    assert get("zh-CN").terms_from("ja", "大家早上好。") == "大家早上好。"


UNITS_THAT_STATE_SOMETHING = [
    ("[[1]]大家早上好，[[2]]下午就累了。", "大家早上好，"),
    ("[[1]]各位早上好，[[2]]晚上就不行了。", "各位早上好，"),
    ("[[1]]大家早上好，[[2]]夜裡才睡。", "大家早上好，"),
    ("[[1]]大家早上好，[[2]]白天就累了。", "大家早上好，"),
    ("[[1]]各位早上好，[[2]]黃昏才忙。", "各位早上好，"),
    ("[[1]]大家早上好，[[2]]下班就不行了。", "大家早上好，"),
    ("[[1]]各位早上好，[[2]]凌晨才睡。", "各位早上好，"),
    ("[[1]]大家早上好，[[2]]日落以後就差。", "大家早上好，"),
    ("[[1]]各位早上好，[[2]]十二點以後就差。", "各位早上好，"),
    ("[[1]]大家早上好[[2]]，下午就累了。", "大家早上好"),
    ("[[1]]大家早上好，[[2]]不過[[3]]下午就累了。", "大家早上好，"),
]


def split_unit(zh: str, *, whole: bool = True) -> dict[int, str]:
    count = zh.count("[[")
    ids = tuple(range(1, count + 1))
    cues = [Cue(i, i * 2000, i * 2000 + 1500, "Everyone, hello there.") for i in ids]
    request = BatchRequest(units=(ids,), messages=(), whole=(whole,))
    reply = json.dumps({"translations": [{"id": 1, "zh": zh}]}, ensure_ascii=False)
    return parse_reply(reply, request, cues, (), get("zh-TW"))


@pytest.mark.parametrize(("said", "first"), UNITS_THAT_STATE_SOMETHING)
def test_a_sentence_split_over_cues_keeps_its_meaning_as_the_whole_sentence_does(
    said: str, first: str
) -> None:
    whole = said.replace("[[1]]", "").replace("[[2]]", "").replace("[[3]]", "")
    assert taiwan_terms(whole) == whole
    assert split_unit(said)[1] == first


def test_a_split_sentence_that_greets_is_rewritten_as_the_unsplit_one_is() -> None:
    assert taiwan_terms("各位早上好，今天要談談") == "各位早安，今天要談談"
    assert split_unit("[[1]]各位早上好，[[2]]今天要談談")[1] == "各位早安，"
    assert split_unit("[[1]]各位早上好，[[2]]今天要談談")[2] == "今天要談談"
    assert split_unit("[[1]]各位早上好[[2]]今天很高興。")[1] == "各位早安"


def test_a_cue_after_the_first_does_not_open_a_greeting_the_unit_did_not() -> None:
    cues = split_unit("[[1]]我們發現的是，[[2]]大家早上好，[[3]]下午就累了。")
    assert cues[2] == "大家早上好，"


def test_a_unit_that_is_part_of_a_sentence_never_has_its_greeting_rewritten() -> None:
    for said in ("[[1]]各位早上好，[[2]]今天要談談", "[[1]]各位早上好，[[2]]今天一早就開始，"):
        assert split_unit(said, whole=False)[1] == "各位早上好，"
    request = BatchRequest(units=((1,),), messages=(), whole=(False,))
    cues = [Cue(1, 0, 1000, "Good morning everyone,")]
    reply = json.dumps({"translations": [{"id": 1, "zh": "大家早上好，"}]}, ensure_ascii=False)
    assert parse_reply(reply, request, cues, (), get("zh-TW")) == {1: "大家早上好，"}


EN = SOURCES["en"]
ZH_TW = get("zh-TW")


def cue_list(texts: Sequence[str], zh: Sequence[str] = ()) -> list[Cue]:
    return [
        Cue(i + 1, i * 1000, i * 1000 + 900, text, zh=zh[i] if i < len(zh) else "")
        for i, text in enumerate(texts)
    ]


def translate_with(
    cues: list[Cue],
    said: Mapping[int, str],
    *,
    unreadable: Sequence[Sequence[int]] = (),
    batch_size: int = translate.BATCH_SIZE,
) -> tuple[list[Cue], list[list[int]]]:
    """Run the real `translate.run` with a model that writes `said[id]` for each cue of a unit.
    A request for exactly the cue ids in `unreadable` gets a reply that is not JSON."""
    asked: list[list[int]] = []

    def chat(messages: Sequence[Message], temperature: float) -> str:
        body = json.loads(messages[-1]["content"])
        units: list[tuple[int, list[int]]] = []
        for entry in body["translate"]:
            text = next(v for k, v in entry.items() if k != "id")
            marked = [int(n) for n in re.findall(r"\[\[(\d+)\]\]", text)]
            units.append((entry["id"], marked or [entry["id"]]))
        asked.append([i for _, ids in units for i in ids])
        if asked[-1] in [list(ids) for ids in unreadable]:
            return "not json at all"
        entries = [
            {
                "id": first,
                ZH_TW.prompt.key: said[first]
                if len(ids) == 1
                else "".join(f"[[{i}]]{said[i]}" for i in ids),
            }
            for first, ids in units
        ]
        return json.dumps({"translations": entries}, ensure_ascii=False)

    result = translate.run(
        cues,
        chat,
        max_retries=0,
        sleep=lambda _: None,
        lang=ZH_TW,
        source=EN,
        batch_size=batch_size,
    )
    return result, asked


AFTERNOON_TALK = [
    "Good morning everyone,",
    "today we begin early and",
    "the work is hard in the",
    "afternoon, it is tiring.",
]
AFTERNOON_ZH = {1: "各位早上好，", 2: "今天一早就開始，", 3: "下午的工作很辛苦，", 4: "真的很累。"}


def test_the_halves_of_a_batch_that_failed_do_not_rewrite_a_greeting_the_sentence_denies() -> None:
    cues = cue_list(AFTERNOON_TALK)
    result, asked = translate_with(cues, AFTERNOON_ZH, unreadable=[[1, 2, 3, 4]])
    assert asked == [[1, 2, 3, 4], [1, 2], [3, 4]]
    assert [c.zh for c in result] == list(AFTERNOON_ZH.values())
    assert [c.zh for c in translate_with(cues, AFTERNOON_ZH)[0]] == list(AFTERNOON_ZH.values())


def test_a_sentence_cut_at_the_unit_limit_keeps_a_greeting_the_later_hour_denies() -> None:
    texts = ["Everyone is fine in the morning"] + [f"and so on part {i}" for i in range(2, 7)]
    texts += ["but not in the afternoon", "at all."]
    said = {1: "大家早上好，", 7: "但下午就不行，", 8: "完全不行。"}
    said |= {i: "一直" for i in range(2, 7)}
    result, asked = translate_with(cue_list(texts), said, batch_size=20)
    assert asked == [[1, 2, 3, 4, 5, 6, 7, 8]]
    assert [c.zh for c in result] == [said[i] for i in range(1, 9)]


def test_the_second_cut_of_a_long_sentence_does_not_open_a_greeting_either() -> None:
    texts = [f"and so on part {i}" for i in range(1, 7)] + ["Good morning everyone,", "friends."]
    said = {i: "一直" for i in range(1, 7)} | {7: "大家早上好，", 8: "朋友們。"}
    result, _ = translate_with(cue_list(texts), said, batch_size=20)
    assert result[6].zh == "大家早上好，"


def test_a_resume_that_leaves_a_cut_sentence_does_not_rewrite_its_greeting() -> None:
    texts = ["Good morning everyone,", "in the afternoon it is tiring."]
    said = {1: "各位早上好，", 2: "下午就累了。"}
    resumed = cue_list(texts, ["", said[2]])
    assert translate_with(resumed, said)[0][0].zh == "各位早上好，"
    texts = ["We begin with this,", "good morning everyone, let us start."]
    after = cue_list(texts, ["我們從這裡開始，"])
    kept = translate_with(after, {2: "各位早上好，我們開始吧。"})[0][1].zh
    assert kept == "各位早上好，我們開始吧。"


def test_a_sentence_that_greets_and_is_whole_is_still_rewritten_in_every_path() -> None:
    single = cue_list(["Good morning everyone."])
    assert translate_with(single, {1: "大家早上好。"})[0][0].zh == "大家早安。"
    two = cue_list(["Good morning everyone,", "let us start."])
    said = {1: "各位早上好，", 2: "我們開始吧。"}
    assert [c.zh for c in translate_with(two, said)[0]] == ["各位早安，", "我們開始吧。"]
    pair = cue_list(["Good morning everyone.", "Hello friends."])
    said = {1: "大家早上好。", 2: "朋友們好。"}
    result, asked = translate_with(pair, said, unreadable=[[1, 2]])
    assert asked == [[1, 2], [1], [2]]
    assert [c.zh for c in result] == ["大家早安。", "朋友們好。"]


def flags(texts: Sequence[str], zh: Sequence[str] = (), limit: int = 6) -> list[bool]:
    cues = cue_list(texts, zh)
    runs = translate.plan_batches(cues, 50, limit, EN)
    return [unit.whole for batch in runs for unit in batch.units]


def test_the_planner_marks_a_unit_whole_only_when_it_opens_and_ends_a_sentence() -> None:
    assert flags(["Hello everyone.", "Welcome."]) == [True, True]
    assert flags(["Hello everyone,", "welcome."]) == [True]
    assert flags([f"part {i}" for i in range(1, 9)] + ["end."]) == [False, False]
    assert flags(["One,", "two,", "three,", "four.", "Five."], limit=3) == [False, False, True]
    assert flags(["Done.", "and then", "more."], ["完成。"]) == [True]
    assert flags(["Open and", "then done."], ["", "然後完成。"]) == [False]
    assert flags(["Start,", "mid,", "end."], ["開始，", "", ""]) == [False]
    assert flags(["Fine.", "Open and", "done."], ["", "", "完成。"]) == [True, False]


def test_a_unit_cut_in_halves_is_never_whole() -> None:
    unit = translate.Unit(0, 5, whole=True)
    halves = translate.Batch((unit,)).halves()
    assert [u.whole for half in halves for u in half.units] == [False, False]
    pair = translate.Batch((replace(unit, stop=1), translate.Unit(1, 2, whole=True)))
    assert [u.whole for half in pair.halves() for u in half.units] == [True, True]
    assert [(u.start, u.stop) for u in sentence_units(cue_list(["a", "b."]), 0, 2, 6)] == [(0, 2)]
