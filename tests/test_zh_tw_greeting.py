"""Taiwan says 早安 for the greeting the model writes as 早上好. The same characters elsewhere mean
"this morning was very ...", and those stay."""

from __future__ import annotations

import pytest

from backend.core.languages import get
from backend.core.zh_tw import taiwan_terms

GREETINGS = [
    ("早上好", "早安"),
    ("早上好。", "早安。"),
    ("早上好！", "早安！"),
    ("大家早上好。", "大家早安。"),
    ("各位早上好，我是主持人。", "各位早安，我是主持人。"),
    ("各位來賓早上好", "各位來賓早安"),
    ("早上好，大家好。", "早安，大家好。"),
    ("早上好大家。", "早安大家。"),
    ("早上好各位，歡迎光臨。", "早安各位，歡迎光臨。"),
    ("早上好大家好", "早安大家好"),
    ("早上好啊！", "早安啊！"),
    ("老師早上好", "老師早安"),
    ("嗨，早上好。", "嗨，早安。"),
    ("他笑著說「早上好」。", "他笑著說「早安」。"),
    ("[[3]]早上好[[4]]今天很高興。", "[[3]]早安[[4]]今天很高興。"),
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
]


@pytest.mark.parametrize(("said", "taiwan"), GREETINGS)
def test_the_greeting_is_written_as_taiwan_says_it(said: str, taiwan: str) -> None:
    assert taiwan_terms(said) == taiwan


@pytest.mark.parametrize("said", OTHER_MEANINGS)
def test_the_same_characters_that_greet_nobody_stay(said: str) -> None:
    assert taiwan_terms(said) == said


def test_only_traditional_chinese_for_taiwan_rewrites_it() -> None:
    assert get("zh-TW").terms_from("ja", "早上好。") == "早安。"
    assert get("zh-TW").terms_from("en", "早上好。") == "早安。"
    assert get("zh-CN").terms_from("ja", "早上好。") == "早上好。"
