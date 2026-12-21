from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

import pytest

from backend.core import summarize
from backend.core.languages import get
from backend.core.source_langs import get_source
from backend.core.summarize import Gap, Line, SummaryDoc, SummaryError
from backend.llm.ask import MAX_RETRIES
from backend.llm.client import Message

LINES = [Line(i * 4000, i * 4000 + 3500, f"今日は図書館の話の{i}番目です。") for i in range(8)]
TIMES = ("00:00", "00:08", "00:16", "00:24")
ATTEMPTS = MAX_RETRIES + 1
GOOD = ("圖書館取消了紙本表格。", "麵包店減少了品項。", "志工每週六修理自行車。")
KANA = "田んぼに12個の感測器を設置した。"


class Model:
    """A model that writes the same notes however often it is told they are wrong. The final
    summary is written from `written`, changed by `final`."""

    def __init__(
        self,
        *notes: str,
        topic: str = "圖書館與市場",
        final: Mapping[str, object] | None = None,
        written: str = "圖書館改善了借書流程。",
    ) -> None:
        self.maps: list[tuple[str, Sequence[str]]] = [(topic, notes)]
        self.written = written
        self.final = dict(final or {})
        self.asked: list[str] = []
        self.reduce_users: list[str] = []

    @property
    def map_calls(self) -> int:
        return sum(user.startswith("Part ") for user in self.asked)

    def __call__(self, messages: Sequence[Message], temperature: float) -> str:
        user = messages[1]["content"]
        self.asked.append(user)
        if user.startswith("Part "):
            topic, notes = self.maps[min(self.map_calls, len(self.maps)) - 1]
            points = [{"at": at, "text": note} for at, note in zip(TIMES, notes, strict=False)]
            return json.dumps({"topic": topic, "points": points}, ensure_ascii=False)
        self.reduce_users.append(user)
        chapters = 1 if "Write 1 chapter" in user else 2
        reply: dict[str, object] = {
            "one_liner": self.written,
            "chapters": [
                {"at": at, "title": self.written[:12], "summary": self.written}
                for at in ("00:00", "00:24")[:chapters]
            ],
            "key_points": [self.written],
            "takeaways": [],
        }
        reply.update(self.final)
        reply["chapters"] = reply["chapters"][:chapters]  # type: ignore[index]
        return json.dumps(reply, ensure_ascii=False)


def summarise(
    model: summarize.ChatFn,
    source: str = "ja",
    target: str = "zh-TW",
    lines: Sequence[Line] = LINES,
) -> SummaryDoc:
    return summarize.run(
        lines,
        model,
        target,
        source=get_source(source).toward(get(target)),
        sleep=lambda _: None,
    )


def notes_sent(model: Model) -> list[str]:
    return [
        line.split("] ", 1)[1] for line in model.reduce_users[0].splitlines() if line[:1] == "["
    ]


def test_a_refused_note_is_left_out() -> None:
    model = Model(*GOOD, KANA)
    doc = summarise(model)
    assert not doc.gaps and not doc.result.degraded
    assert notes_sent(model) == list(GOOD)
    assert model.map_calls == ATTEMPTS


def test_a_part_with_every_note_refused_is_a_gap_and_nothing_else_is_asked() -> None:
    lines = [Line(i * 4000, i * 4000 + 3500, "今日は図書館の話をします。" * 3) for i in range(70)]
    asked: list[str] = []

    def chat(messages: Sequence[Message], temperature: float) -> str:
        user = messages[1]["content"]
        if user.startswith("Part "):
            asked.append(user.split(" of ")[0])
            at = user.split("these times: ")[1].splitlines()[0].rstrip(".").split(", ")[0]
            note = GOOD[0] if user.startswith("Part 1 ") else KANA
            return json.dumps({"topic": "圖書館", "points": [{"at": at, "text": note}]})
        asked.append("summary")
        assert KANA not in user
        return json.dumps(
            {
                "one_liner": "圖書館改善了流程。",
                "chapters": [{"at": "00:00", "title": "開場", "summary": "介紹圖書館。"}],
                "key_points": ["借書變快了。"],
            }
        )

    source = get_source("ja").toward(get("zh-TW"))
    windows = summarize.make_windows(lines, 1500, 0, source.chars_per_token)
    doc = summarize.run(lines, chat, "zh-TW", source=source, window_tokens=1500, overlap_tokens=0)
    assert doc.gaps == (Gap(windows[1].start_ms, windows[1].end_ms),)
    assert asked == ["Part 1", *["Part 2"] * ATTEMPTS, "summary"]
    missing = f"- {summarize.clock(doc.gaps[0].start_ms)} - {summarize.clock(doc.gaps[0].end_ms)}"
    assert missing in summarize.render_summary(doc)


def test_a_talk_with_every_note_refused_has_no_summary() -> None:
    model = Model(KANA)
    with pytest.raises(SummaryError):
        summarise(model)
    assert model.map_calls == len(model.asked) == ATTEMPTS


@pytest.mark.parametrize(
    ("source", "target", "good", "bad", "written"),
    [
        pytest.param(
            "ja+en",
            "zh-TW",
            "圖書館取消了紙本表格。",
            "自転車修理站每週開放。",
            "圖書館改善了借書流程。",
            id="mixed",
        ),
        pytest.param(
            "ja",
            "en",
            "The library dropped its paper forms.",
            "The shop of 林さん opened 12 years ago.",
            "The library improved its lending.",
            id="english target",
        ),
        pytest.param(
            "ja",
            "ko",
            "도서관은 종이 양식을 없앴다.",
            "가게는 12年 전에 パン을 팔기 시작했다.",
            "도서관이 대출 절차를 개선했다.",
            id="korean target",
        ),
        pytest.param(
            "zh",
            "ja",
            "図書館は紙の申込書をやめました。",
            "去年一千二百余台修理、三百余台児童完成。",
            "図書館は貸し出しを改善しました。",
            id="chinese into japanese",
        ),
        pytest.param(
            "zh",
            "en",
            "The library dropped its paper forms.",
            "分享者介紹圖書館改善借書流程的經驗。",
            "The library improved its lending.",
            id="chinese into english",
        ),
    ],
)
def test_one_refused_note_never_costs_a_part_on_any_checked_route(
    source: str, target: str, good: str, bad: str, written: str
) -> None:
    model = Model(good, bad, topic=good[:12], written=written)
    doc = summarise(model, source, target)
    assert not doc.gaps and not doc.result.degraded
    assert notes_sent(model) == [good]
    assert len(model.asked) == ATTEMPTS + 1


def test_the_attempt_with_the_most_good_notes_is_the_one_kept() -> None:
    japanese = ("学校は雨水を使っている。", "血圧の管理を改善した。")
    model = Model(*GOOD, KANA)
    model.maps = [("圖書館", (*GOOD, KANA)), *[("図書館の話", japanese)] * MAX_RETRIES]
    summarise(model)
    assert notes_sent(model) == list(GOOD)


def test_an_english_talk_that_keeps_failing_is_asked_nothing_more() -> None:
    asked: list[str] = []

    def chat(messages: Sequence[Message], temperature: float) -> str:
        asked.append(messages[1]["content"])
        return json.dumps({"topic": "t", "points": [{"at": "99:00", "text": "x"}]})

    with pytest.raises(SummaryError):
        summarize.run(LINES, chat, "zh-TW", sleep=lambda _: None)
    assert len(asked) == ATTEMPTS


LONG = [Line(i * 4000, i * 4000 + 3500, "今日は図書館の話をします。") for i in range(100)]
FERRY = "澎湖のフェリー会社が予約を始めた。"


class Spread(Model):
    """Notes at every time asked, so the final summary may have two chapters."""

    def __call__(self, messages: Sequence[Message], temperature: float) -> str:
        user = messages[1]["content"]
        if not user.startswith("Part "):
            return super().__call__(messages, temperature)
        self.asked.append(user)
        times = user.split("these times: ")[1].splitlines()[0].rstrip(".").split(", ")
        points = [{"at": time, "text": f"{time} 的筆記"} for time in times]
        return json.dumps({"topic": "圖書館", "points": points}, ensure_ascii=False)


def chapters_with(summary: str) -> list[dict[str, str]]:
    return [
        {"at": "00:00", "title": "開場", "summary": "介紹圖書館。"},
        {"at": "06:00", "title": "渡輪", "summary": summary},
    ]


def final(**changed: object) -> dict[str, object]:
    return {"chapters": chapters_with("說明渡輪預約。"), **changed}


def test_a_key_point_or_takeaway_in_the_wrong_language_is_left_out_and_the_summary_says_so() -> (
    None
):
    model = Spread(final=final(key_points=["預約縮短了排隊時間。", FERRY], takeaways=[FERRY]))
    doc = summarise(model, lines=LONG)
    assert doc.result.degraded and len(doc.result.chapters) == 2
    assert doc.result.key_points == ("預約縮短了排隊時間。",)
    assert doc.result.takeaways == ()
    assert len(model.reduce_users) == ATTEMPTS


@pytest.mark.parametrize(
    ("changed", "attempts", "degraded"),
    [
        pytest.param({"one_liner": FERRY}, 2 * ATTEMPTS, True, id="one-line summary"),
        pytest.param({"key_points": [FERRY]}, 2 * ATTEMPTS, True, id="every key point"),
        pytest.param({"chapters": chapters_with(FERRY)}, ATTEMPTS + 1, False, id="a chapter"),
    ],
)
def test_a_line_nothing_can_stand_in_for_gives_up_chapters_and_asks_for_no_translation(
    changed: dict[str, object], attempts: int, degraded: bool
) -> None:
    model = Spread(final=final(**changed))
    doc = summarise(model, lines=LONG)
    assert len(doc.result.chapters) == 1
    assert doc.result.degraded == degraded
    assert len(model.reduce_users) == attempts
    assert len(model.asked) == model.map_calls + attempts


def test_a_line_too_long_to_show_is_left_out_and_the_summary_says_so() -> None:
    model = Spread(final=final(key_points=["借書變快了。", "很長" * 300]))
    doc = summarise(model, lines=LONG)
    assert doc.result.key_points == ("借書變快了。",)
    assert len(doc.result.chapters) == 2 and doc.result.degraded


def test_one_takeaway_too_many_does_not_cost_the_chapters() -> None:
    takeaways = [f"第{i}點建議。" for i in range(6)]
    model = Spread(final=final(takeaways=takeaways))
    doc = summarise(model, lines=LONG)
    assert doc.result.takeaways == tuple(takeaways[:5])
    assert len(doc.result.chapters) == 2 and not doc.result.degraded
    assert len(model.reduce_users) == ATTEMPTS


def test_a_reply_with_too_many_takeaways_is_still_asked_for_again_first() -> None:
    model = Spread(final=final(takeaways=[f"第{i}點建議。" for i in range(6)]))

    def second_time_right(messages: Sequence[Message], temperature: float) -> str:
        reply = model(messages, temperature)
        if len(model.reduce_users) == 2:
            model.final["takeaways"] = ["一點建議。"]
            return model(messages, temperature)
        return reply

    assert summarise(second_time_right, lines=LONG).result.takeaways == ("一點建議。",)


@pytest.mark.parametrize(
    "changed",
    [
        pytest.param({"chapters": chapters_with("说明渡轮预约。")}, id="a chapter"),
        pytest.param(final(key_points=["借書變快了。", "说明渡轮预约。"]), id="a key point"),
    ],
)
def test_an_english_talk_still_gives_up_its_chapters_as_before(changed: dict[str, object]) -> None:
    model = Spread(final=changed)
    lines = [
        Line(i * 4000, i * 4000 + 3500, "Today we talk about the library.") for i in range(100)
    ]
    doc = summarize.run(lines, model, "zh-TW", sleep=lambda _: None)
    assert len(doc.result.chapters) == 1
    assert len(model.reduce_users) > ATTEMPTS


def test_a_chapter_title_in_simplified_characters_is_written_in_traditional() -> None:
    chapters = chapters_with("說明渡輪預約。")
    chapters[1]["title"] = "渡轮预约"
    model = Spread(final={"chapters": chapters})
    doc = summarise(model, lines=LONG)
    assert [c.title for c in doc.result.chapters] == ["開場", "渡輪預約"]
    assert not doc.result.degraded
    assert len(model.reduce_users) == 1


def test_a_summary_line_in_simplified_characters_is_still_refused() -> None:
    chapters = chapters_with("说明渡轮预约。")
    model = Spread(final={"chapters": chapters})
    doc = summarise(model, lines=LONG)
    assert len(doc.result.chapters) == 1
    assert len(model.reduce_users) == ATTEMPTS + 1


def an_earlier_reply_then_nonsense(model: Spread) -> summarize.ChatFn:
    """The first reply to the summary request is `model`'s, and every later one is not JSON."""

    def chat(messages: Sequence[Message], temperature: float) -> str:
        if messages[1]["content"].startswith("Part ") or not model.reduce_users:
            return model(messages, temperature)
        model.reduce_users.append(messages[1]["content"])
        return "I cannot write that."

    return chat


def test_a_reply_that_a_later_one_followed_is_still_snapped_to_a_late_note() -> None:
    early = [
        {"at": "00:00", "title": "開場", "summary": "介紹圖書館。"},
        {"at": "00:48", "title": "渡輪", "summary": "說明渡輪預約。"},
    ]
    model = Spread(final={"chapters": early})
    doc = summarise(an_earlier_reply_then_nonsense(model), lines=LONG)
    assert [c.title for c in doc.result.chapters] == ["開場", "渡輪"]
    assert doc.result.chapters[1].start_ms > 48000
    assert len(model.reduce_users) == ATTEMPTS
    assert not doc.result.degraded


def test_a_reply_that_a_later_one_followed_is_still_mended() -> None:
    model = Spread(final=final(key_points=["預約縮短了排隊時間。", FERRY]))
    doc = summarise(an_earlier_reply_then_nonsense(model), lines=LONG)
    assert len(doc.result.chapters) == 2
    assert doc.result.key_points == ("預約縮短了排隊時間。",)
    assert len(model.reduce_users) == ATTEMPTS
