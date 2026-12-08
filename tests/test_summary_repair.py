from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

import pytest

from backend.core import summarize
from backend.core.languages import get
from backend.core.source_langs import get_source
from backend.core.summarize import Line, Parts, SummaryDoc, SummaryError
from backend.llm.ask import MAX_RETRIES
from backend.llm.client import Message

LINES = [Line(i * 4000, i * 4000 + 3500, "今日は図書館と市場の話をします。" * 3) for i in range(8)]
TIMES = ("00:00", "00:08", "00:16", "00:24")


class Model:
    """A model that writes the same notes however often it is told they are wrong. `repairs` maps a
    note to what it answers when asked to translate it; any other note comes back unchanged. The
    final summary is written from `final`."""

    def __init__(
        self,
        *notes: str,
        repairs: Mapping[str, str] | None = None,
        topic: str = "圖書館與市場",
        final: Mapping[str, object] | None = None,
        written: str = "圖書館改善了借書流程。",
    ) -> None:
        self.maps = [(topic, notes)]
        self.repairs = dict(repairs or {})
        self.written = written
        self.final = dict(final or {})
        self.asked_to_repair: list[str] = []
        self.map_calls = 0
        self.reduce_users: list[str] = []

    def __call__(self, messages: Sequence[Message], temperature: float) -> str:
        user = messages[1]["content"]
        if user.startswith("Part "):
            topic, notes = self.maps[min(self.map_calls, len(self.maps) - 1)]
            self.map_calls += 1
            points = [{"at": at, "text": note} for at, note in zip(TIMES, notes, strict=False)]
            return json.dumps({"topic": topic, "points": points}, ensure_ascii=False)
        if user.startswith("Translate into "):
            text = json.loads(user.split("\n", 1)[1])["text"]
            self.asked_to_repair.append(text)
            return json.dumps({"text": self.repairs.get(text, text)}, ensure_ascii=False)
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
    model: Model,
    source: str = "ja",
    target: str = "zh-TW",
    lines: Sequence[Line] = LINES,
    parts: Parts | None = None,
) -> SummaryDoc:
    return summarize.run(
        lines,
        model,
        target,
        parts=parts,
        source=get_source(source).toward(get(target)),
        sleep=lambda _: None,
    )


def notes_sent(model: Model) -> list[str]:
    return [
        line.split("] ", 1)[1] for line in model.reduce_users[0].splitlines() if line[:1] == "["
    ]


GOOD = ("圖書館取消了紙本表格。", "麵包店減少了品項。", "志工每週六修理自行車。")
KANA = "田んぼに12個の感測器を設置した。"
KANA_IN_CHINESE = "田裡設置了12個感測器。"


def test_a_note_left_in_japanese_is_translated_and_the_part_is_kept() -> None:
    model = Model(*GOOD, KANA, repairs={KANA: KANA_IN_CHINESE})
    doc = summarise(model)
    assert not doc.gaps and not doc.result.degraded
    assert notes_sent(model) == [*GOOD, KANA_IN_CHINESE]
    assert model.map_calls == MAX_RETRIES + 1
    assert model.asked_to_repair == [KANA]


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(KANA, id="echoed"),
        pytest.param("田裡设置了12個感測器。", id="simplified"),
        pytest.param("田裡設置了21個感測器。", id="changed number"),
        pytest.param("田裡設置了感測器。", id="lost number"),
        pytest.param("", id="empty"),
    ],
)
def test_a_note_with_no_good_translation_is_left_out_and_the_rest_kept(answer: str) -> None:
    model = Model(*GOOD, KANA, repairs={KANA: answer})
    doc = summarise(model)
    assert not doc.gaps and not doc.result.degraded
    assert notes_sent(model) == list(GOOD)


def test_a_word_in_japanese_characters_that_comes_back_unchanged_is_not_kept() -> None:
    untranslated = "自転車修理站提供免費維修服務。"
    model = Model(*GOOD, untranslated)
    summarise(model)
    assert notes_sent(model) == list(GOOD)


JAPANESE_REPLY = {
    "僅かな人気商品のみを作る。": "只製作少數熱門商品。",
    "学校は雨水を使っている。": "學校使用雨水。",
    "血圧の管理を改善した。": "血壓管理有所改善。",
}


def test_a_reply_wholly_in_japanese_is_translated_note_by_note() -> None:
    model = Model(*JAPANESE_REPLY, repairs=JAPANESE_REPLY, topic="各地の取り組み")
    doc = summarise(model)
    assert not doc.gaps
    assert notes_sent(model) == list(JAPANESE_REPLY.values())
    assert "各地の取り組み" not in model.reduce_users[0]


def test_a_part_with_no_note_in_the_right_language_stays_a_gap() -> None:
    with pytest.raises(SummaryError):
        summarise(Model(*JAPANESE_REPLY))


def test_the_attempt_with_the_most_good_notes_is_the_one_kept() -> None:
    model = Model(*GOOD, KANA)
    model.maps = [
        ("圖書館", (*GOOD, KANA)),
        ("図書館の話", tuple(JAPANESE_REPLY)),
        ("図書館の話", tuple(JAPANESE_REPLY)),
        ("図書館の話", tuple(JAPANESE_REPLY)),
    ]
    summarise(model)
    assert notes_sent(model) == list(GOOD)


def test_a_repaired_part_is_not_asked_for_again() -> None:
    parts = Parts()
    summarise(Model(*GOOD, KANA, repairs={KANA: KANA_IN_CHINESE}), parts=parts)
    again = Model()
    doc = summarise(again, parts=summarize.parse_parts(summarize.render_parts(parts)))
    assert not doc.gaps
    assert again.map_calls == 0 and not again.asked_to_repair and not again.reduce_users


@pytest.mark.parametrize(
    ("source", "target", "good", "bad", "mended", "written"),
    [
        pytest.param(
            "ja+en",
            "zh-TW",
            "圖書館取消了紙本表格。",
            "自転車修理站每週開放。",
            "自行車修理站每週開放。",
            "圖書館改善了借書流程。",
            id="mixed",
        ),
        pytest.param(
            "ja",
            "zh-CN",
            "图书馆取消了纸质表格。",
            "店主林さん开店12年。",
            "店主林开店12年。",
            "图书馆改善了借书流程。",
            id="simplified target",
        ),
        pytest.param(
            "ja",
            "en",
            "The library dropped its paper forms.",
            "The shop of 林さん opened 12 years ago.",
            "Lin's shop opened 12 years ago.",
            "The library improved its lending.",
            id="english target",
        ),
        pytest.param(
            "ja",
            "ko",
            "도서관은 종이 양식을 없앴다.",
            "가게는 12年 전에 パン을 팔기 시작했다.",
            "가게는 12년 전에 빵을 팔기 시작했다.",
            "도서관이 대출 절차를 개선했다.",
            id="korean target",
        ),
        pytest.param(
            "zh",
            "ja",
            "図書館は紙の申込書をやめました。",
            "去年一千二百余台修理、三百余台児童完成。",
            "昨年は1200台を修理し、子どもが300台を仕上げました。",
            "図書館は貸し出しを改善しました。",
            id="chinese into japanese",
        ),
        pytest.param(
            "zh",
            "en",
            "The library dropped its paper forms.",
            "分享者介紹圖書館改善借書流程的經驗。",
            "The speaker shares how the library improved lending.",
            "The library improved its lending.",
            id="chinese into english",
        ),
    ],
)
def test_one_refused_note_never_costs_a_part_on_any_checked_route(
    source: str, target: str, good: str, bad: str, mended: str, written: str
) -> None:
    model = Model(good, bad, repairs={bad: mended}, topic=good[:12], written=written)
    doc = summarise(model, source, target)
    assert not doc.gaps and not doc.result.degraded
    assert notes_sent(model) == [good, mended]


def test_an_english_talk_that_keeps_failing_is_asked_nothing_more() -> None:
    asked: list[str] = []

    def chat(messages: Sequence[Message], temperature: float) -> str:
        asked.append(messages[1]["content"])
        return json.dumps({"topic": "t", "points": [{"at": "99:00", "text": "x"}]})

    with pytest.raises(SummaryError):
        summarize.run(LINES, chat, "zh-TW", sleep=lambda _: None)
    assert len(asked) == MAX_RETRIES + 1


LONG = [Line(i * 4000, i * 4000 + 3500, "今日は図書館の話をします。") for i in range(100)]
CHINESE_NAME = "澎湖のフェリー会社が予約を始めた。"


class Spread(Model):
    """Notes at every time asked, so the final summary may have two chapters."""

    def __call__(self, messages: Sequence[Message], temperature: float) -> str:
        user = messages[1]["content"]
        if not user.startswith("Part "):
            return super().__call__(messages, temperature)
        times = user.split("these times: ")[1].splitlines()[0].rstrip(".").split(", ")
        points = [{"at": time, "text": GOOD[0]} for time in times]
        return json.dumps({"topic": "圖書館", "points": points}, ensure_ascii=False)


def chapters_with(summary: str) -> list[dict[str, str]]:
    return [
        {"at": "00:00", "title": "開場", "summary": "介紹圖書館。"},
        {"at": "06:00", "title": "渡輪", "summary": summary},
    ]


def test_one_line_of_the_final_summary_in_japanese_does_not_cost_its_chapters() -> None:
    mended = "澎湖的渡輪公司開始受理預約。"
    model = Spread(final={"chapters": chapters_with(CHINESE_NAME)}, repairs={CHINESE_NAME: mended})
    doc = summarise(model, lines=LONG)
    assert not doc.result.degraded
    assert [chapter.summary for chapter in doc.result.chapters] == ["介紹圖書館。", mended]
    assert len(model.reduce_users) == MAX_RETRIES + 1


def test_a_key_point_with_no_good_translation_is_left_out_of_the_final_summary() -> None:
    model = Spread(
        final={
            "chapters": chapters_with("說明渡輪預約。"),
            "key_points": ["預約縮短了排隊時間。", CHINESE_NAME],
            "takeaways": [CHINESE_NAME],
        }
    )
    doc = summarise(model, lines=LONG)
    assert not doc.result.degraded and len(doc.result.chapters) == 2
    assert doc.result.key_points == ("預約縮短了排隊時間。",)
    assert doc.result.takeaways == ()


def test_an_english_talk_still_gives_up_its_chapters_as_before() -> None:
    model = Spread(final={"chapters": chapters_with("说明渡轮预约。")})
    lines = [
        Line(i * 4000, i * 4000 + 3500, "Today we talk about the library.") for i in range(100)
    ]
    doc = summarize.run(lines, model, "zh-TW", sleep=lambda _: None)
    assert len(doc.result.chapters) == 1
    assert not model.asked_to_repair
