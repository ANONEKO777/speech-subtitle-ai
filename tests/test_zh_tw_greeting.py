"""Taiwan says 早安 for the greeting the model writes as 早上好. The same characters also mean
"it is good in the morning" or open "this morning was very ...", so only a greeting that names the
people greeted is rewritten. A missed greeting is fine, a changed meaning is not."""

from __future__ import annotations

import json

import pytest

from backend.core.languages import get
from backend.core.model import Cue
from backend.core.translate import BatchRequest, parse_reply
from backend.core.zh_tw import taiwan_terms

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


def split_unit(zh: str) -> dict[int, str]:
    count = zh.count("[[")
    ids = tuple(range(1, count + 1))
    cues = [Cue(i, i * 2000, i * 2000 + 1500, "Everyone, hello there.") for i in ids]
    request = BatchRequest(units=(ids,), messages=())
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
