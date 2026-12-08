from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from backend.core import summarize
from backend.core.languages import get
from backend.core.repair_checks import numbers
from backend.core.source_langs import get_source
from backend.core.summarize import Line, Parts, SummaryDoc, SummaryError
from backend.llm.ask import MAX_RETRIES
from backend.llm.client import LlmError, Message

LINES = [Line(i * 4000, i * 4000 + 3500, f"今日は図書館の話の{i}番目です。") for i in range(8)]
TIMES = ("00:00", "00:08", "00:16", "00:24")
ATTEMPTS = MAX_RETRIES + 1


def is_repair(messages: Sequence[Message]) -> bool:
    return messages[1]["content"].startswith("Translate into ")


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
        self.maps: list[tuple[str, Sequence[str]]] = [(topic, notes)]
        self.repairs = dict(repairs or {})
        self.written = written
        self.final = dict(final or {})
        self.asked_to_repair: list[str] = []
        self.repair_requests: list[str] = []
        self.map_calls = 0
        self.reduce_users: list[str] = []

    def __call__(self, messages: Sequence[Message], temperature: float) -> str:
        user = messages[1]["content"]
        if user.startswith("Part "):
            topic, notes = self.maps[min(self.map_calls, len(self.maps) - 1)]
            self.map_calls += 1
            points = [{"at": at, "text": note} for at, note in zip(TIMES, notes, strict=False)]
            return json.dumps({"topic": topic, "points": points}, ensure_ascii=False)
        if is_repair(messages):
            text = json.loads(user.rsplit("\n", 1)[1])["text"]
            self.asked_to_repair.append(text)
            self.repair_requests.append(user)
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
    model: summarize.ChatFn,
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


def test_a_refused_note_is_left_out_and_not_translated() -> None:
    model = Model(*GOOD, KANA, repairs={KANA: KANA_IN_CHINESE})
    doc = summarise(model)
    assert not doc.gaps and not doc.result.degraded
    assert notes_sent(model) == list(GOOD)
    assert model.asked_to_repair == []
    assert model.map_calls == ATTEMPTS


def test_a_part_with_nothing_else_is_translated_from_the_lines_that_say_each_note() -> None:
    rain, bread = "学校は雨水を使っている。", "パン屋は品目を減らした。"
    said = [f"これは{i}番目の話です。" for i in range(30)]
    said[3], said[22] = "パン屋は品目を三つに減らしました。", "学校では雨水を使っています。"
    lines = [Line(i * 4000, i * 4000 + 3500, text) for i, text in enumerate(said)]
    model = Model(
        rain, bread, repairs={rain: "學校使用雨水。", bread: "麵包店減少品項。"}, topic="各地の話"
    )
    doc = summarise(model, lines=lines)
    assert not doc.gaps and not doc.result.degraded
    assert notes_sent(model) == ["學校使用雨水。", "麵包店減少品項。"]
    assert "各地の話" not in model.reduce_users[0]
    about_rain, about_bread = model.repair_requests
    assert said[22] in about_rain and said[3] not in about_rain
    assert said[3] in about_bread and said[22] not in about_bread
    assert about_rain.count("\n[") == 6


def test_a_translation_that_stays_wrong_leaves_the_part_a_gap() -> None:
    with pytest.raises(SummaryError):
        summarise(Model(KANA))


def test_a_language_no_rule_can_read_is_never_translated_into() -> None:
    model = Model("パンを売る。", repairs={"パンを売る。": "빵을 판다."}, topic="パン")
    with pytest.raises(SummaryError):
        summarise(model, "ja", "ko")
    assert model.asked_to_repair == []


def only_note(source: str, target: str, note: str, answer: str) -> list[str] | None:
    """The notes of a talk whose one part has `note` alone, translated as `answer`."""
    model = Model(note, repairs={note: answer}, topic=note[:12], written=answer or "無")
    notes: list[str] = []

    def chat(messages: Sequence[Message], temperature: float) -> str:
        reply = model(messages, temperature)
        if model.reduce_users:
            notes[:] = notes_sent(model)
        return reply

    try:
        summarise(chat, source, target)
    except SummaryError:
        return notes or None
    return notes


@pytest.mark.parametrize(
    ("note", "answer"),
    [
        pytest.param(
            "毎週午前7時に放送されます。", "每週日上午7點播出。", id="a day it did not name"
        ),
        pytest.param("現金は使えません。", "可以使用現金。", id="a lost negation"),
        pytest.param("現金が使えます。", "不能使用現金。", id="an added negation"),
        pytest.param("月に1回の味を復活させます。", "每週復活一次口味。", id="week for month"),
        pytest.param("料金は200円です。", "費用是200美元。", id="another currency"),
        pytest.param("5分から40秒に短くなりました。", "從40分鐘縮短至5秒。", id="swapped numbers"),
        pytest.param("参加者は5人です。", "參加者有5萬人。", id="a larger number"),
        pytest.param("参加者は5人です。", "參加者有很多人。", id="a lost number"),
        pytest.param("市場には86の店があります。", "市場內有一些店。", id="一些 counts nothing"),
        pytest.param("一年間で成功率が上がりました。", "成功率提高了。", id="一年 is a number"),
        pytest.param("参加者は三割です。", "參加者有九成。", id="another share"),
        pytest.param(
            "退社時間が早くなった。", "離職時間提早了。", id="leaving work is not quitting"
        ),
        pytest.param("料金は1.5倍です。", "費用是5.1倍。", id="another decimal"),
        pytest.param("土曜日の修理は無料です。", "土曜日修理免費。", id="Japanese words"),
        pytest.param("大丈夫な受付です。", "大丈夫受付。", id="more Japanese words"),
        pytest.param("図書館は無料です。", "도서관은 무료입니다", id="Hangul"),
        pytest.param("図書館は無料です。", "The library is free.", id="English"),
    ],
)
def test_a_translation_that_says_something_else_is_refused(note: str, answer: str) -> None:
    assert only_note("ja", "zh-TW", note, answer) is None


@pytest.mark.parametrize(
    ("note", "answer"),
    [
        pytest.param("1人あたり週に5時間増えた。", "每人每週增加5小時。", id="per person"),
        pytest.param("参加者は5人です。", "參加者有五人。", id="characters for digits"),
        pytest.param("参加者は三割です。", "參加者有30%。", id="tenths for percent"),
        pytest.param("会員は4万5000人です。", "會員有45,000人。", id="units for digits"),
        pytest.param("現金は使えません。", "現金無法使用。", id="the same negation"),
        pytest.param("修理は土曜日です。", "修理在星期六。", id="the same day"),
        pytest.param("退社時間が早くなった。", "下班時間提早了。", id="leaving work"),
        pytest.param("毎週月曜日に放送。", "每週一播出。", id="every Monday"),
        pytest.param("平均四十分早くなった。", "平均提早40分。", id="forty is not 十分"),
        pytest.param("締め切りは4月3日です。", "截止日期是4月3日。", id="the same date"),
    ],
)
def test_a_translation_that_says_the_same_is_kept(note: str, answer: str) -> None:
    note, answer = f"パン屋の話：{note}", f"麵包店：{answer}"
    assert only_note("ja", "zh-TW", note, answer) == [answer]


@pytest.mark.parametrize(
    ("note", "answer"),
    [
        pytest.param("澎湖渡輪引入網路訂位系統", "ポンコツとるりんにゅうシステム", id="no kanji"),
        pytest.param(
            "澎湖渡輪引入網路訂位系統",
            "ポンゴクトーリンウェイネットけいいシステムを導入",
            id="spelled out in kana",
        ),
        pytest.param("返鄉前需準備二年生活費", "返郷前需準備二年生活費", id="no kana"),
        pytest.param(
            "木工博物館增加了很多互動活動", "木工博物館增加了很多互動活動", id="the note again"
        ),
        pytest.param(
            "這家唯一的麵包店每天都有86位客人",
            "この唯一のパン屋には毎日68人の客がいます。",
            id="another number",
        ),
        pytest.param(
            "社區的廣播節目每天早上都會播出", "番組は毎週月曜日の朝に放送されます。", id="a day"
        ),
    ],
)
def test_a_japanese_translation_that_is_not_one_is_refused(note: str, answer: str) -> None:
    assert only_note("zh", "ja", note, answer) is None


@pytest.mark.parametrize(
    ("source", "target", "note", "answer"),
    [
        pytest.param(
            "zh",
            "ja",
            "去年一千二百台由兒童修理完成",
            "昨年は1200台を子どもが修理しました。",
            id="chinese into japanese",
        ),
        pytest.param(
            "zh",
            "ja",
            "社區節目每週一到週五早上七點播出",
            "地域の番組は毎週月曜日から金曜日の午前7時に放送されます。",
            id="every week said with its days",
        ),
        pytest.param(
            "zh",
            "ja",
            "網路訂位系統今年已經正式啟用",
            "ネット予約システムは今年から正式に使えます。",
            id="loanwords for some of the kanji",
        ),
        pytest.param(
            "zh",
            "en",
            "診所借給六十位病人血壓計共兩次",
            "The clinic lent sixty patients monitors twice.",
            id="chinese into english",
        ),
        pytest.param(
            "ja",
            "zh-CN",
            "店主の林さんは開店12年です。",
            "店主林开店12年。",
            id="simplified target",
        ),
    ],
)
def test_each_language_the_rules_read_is_translated_into(
    source: str, target: str, note: str, answer: str
) -> None:
    assert only_note(source, target, note, answer) == [answer]


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("一千二百余台、三百余台", [1200, 300]),
        ("二〇二四年", [2024]),
        ("週三次，週三開放", [3]),
        ("数十人の十分な準備", []),
        ("200 million people, twenty-one of them", [200_000_000, 21]),
        ("百分之三十と8割", [30, 80]),
    ],
)
def test_numbers_are_read_however_they_are_written(text: str, found: list[float]) -> None:
    assert numbers(text) == found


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
    assert model.asked_to_repair == []


def test_the_attempt_with_the_most_good_notes_is_the_one_kept() -> None:
    japanese = ("学校は雨水を使っている。", "血圧の管理を改善した。")
    model = Model(*GOOD, KANA)
    model.maps = [("圖書館", (*GOOD, KANA)), *[("図書館の話", japanese)] * MAX_RETRIES]
    summarise(model)
    assert notes_sent(model) == list(GOOD)


def test_two_rate_limits_on_a_repair_do_not_fail_the_summary() -> None:
    model = Model(KANA, repairs={KANA: KANA_IN_CHINESE})
    limited: list[int] = []

    def chat(messages: Sequence[Message], temperature: float) -> str:
        if is_repair(messages) and len(limited) < 2:
            limited.append(1)
            raise LlmError("rate limited", retryable=True, status=429)
        return model(messages, temperature)

    assert not summarise(chat).gaps
    assert notes_sent(model) == [KANA_IN_CHINESE]


def test_a_part_that_never_passes_costs_a_bounded_number_of_requests() -> None:
    notes = ("学校は雨水を使っている。", "血圧の管理を改善した。")
    model = Model(*notes, *notes, *notes)
    with pytest.raises(SummaryError):
        summarise(model)
    assert model.map_calls == ATTEMPTS
    assert len(model.asked_to_repair) == 3 * ATTEMPTS


def two_parts() -> tuple[list[Line], summarize.ChatFn, list[str]]:
    """A talk of two parts, the second of them written wholly in Japanese, so it is translated."""
    lines = [Line(i * 4000, i * 4000 + 3500, "今日は図書館の話をします。" * 3) for i in range(70)]
    asked: list[str] = []

    def chat(messages: Sequence[Message], temperature: float) -> str:
        user = messages[1]["content"]
        if user.startswith("Part "):
            asked.append(user.split(" of ")[0])
            at = user.split("these times: ")[1].splitlines()[0].rstrip(".").split(", ")[0]
            note = GOOD[0] if user.startswith("Part 1 ") else KANA
            return json.dumps({"topic": "圖書館", "points": [{"at": at, "text": note}]})
        if is_repair(messages):
            asked.append("repair")
            return json.dumps({"text": KANA_IN_CHINESE})
        asked.append("reduce")
        return json.dumps(
            {
                "one_liner": "圖書館改善了流程。",
                "chapters": [{"at": "00:00", "title": "開場", "summary": "介紹圖書館。"}],
                "key_points": ["借書變快了。"],
            }
        )

    return lines, chat, asked


def test_only_the_parts_that_were_translated_are_made_again_when_the_rules_change(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    lines, chat, asked = two_parts()
    parts = Parts()
    source = get_source("ja")

    def run() -> None:
        summarize.run(
            lines, chat, "zh-TW", parts=parts, source=source, window_tokens=1500, overlap_tokens=0
        )

    run()
    state = tmp_path / "summary.parts.json"
    state.write_text(summarize.render_parts(parts), encoding="utf-8")
    asked.clear()
    parts = summarize.parse_parts(state.read_text(encoding="utf-8"))
    run()
    assert asked == [] and not summarize.holds_stale_repairs(state, "zh-TW")

    monkeypatch.setattr(summarize, "_REPAIR_CHECKS", 99)
    assert summarize.holds_stale_repairs(state, "zh-TW")
    run()
    assert asked == [*["Part 2"] * ATTEMPTS, "repair"]


def test_a_talk_with_nothing_translated_is_never_out_of_date(tmp_path: Path) -> None:
    parts = Parts()
    summarise(Model(*GOOD, KANA), parts=parts)
    state = tmp_path / "summary.parts.json"
    state.write_text(summarize.render_parts(parts), encoding="utf-8")
    assert "+" not in "".join(parts.maps)
    assert not summarize.holds_stale_repairs(state, "zh-TW")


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
FERRY_IN_CHINESE = "澎湖的渡輪公司開始受理預約。"


class Spread(Model):
    """Notes at every time asked, so the final summary may have two chapters."""

    def __call__(self, messages: Sequence[Message], temperature: float) -> str:
        user = messages[1]["content"]
        if not user.startswith("Part "):
            return super().__call__(messages, temperature)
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


def test_a_chapter_line_is_translated_from_the_notes_of_that_chapter() -> None:
    model = Spread(final={"chapters": chapters_with(FERRY)}, repairs={FERRY: FERRY_IN_CHINESE})
    doc = summarise(model, lines=LONG)
    assert not doc.result.degraded
    assert [c.summary for c in doc.result.chapters] == ["介紹圖書館。", FERRY_IN_CHINESE]
    assert len(model.reduce_users) == ATTEMPTS
    (asked,) = model.repair_requests
    second = doc.result.chapters[1].start_ms // 1000
    assert f"[{summarize.clock(second * 1000)}] " in asked and "[00:00] " not in asked


def test_a_key_point_or_takeaway_in_the_wrong_language_is_left_out_untranslated() -> None:
    model = Spread(
        final=final(key_points=["預約縮短了排隊時間。", FERRY], takeaways=[FERRY]),
        repairs={FERRY: FERRY_IN_CHINESE},
    )
    doc = summarise(model, lines=LONG)
    assert not doc.result.degraded and len(doc.result.chapters) == 2
    assert doc.result.key_points == ("預約縮短了排隊時間。",)
    assert doc.result.takeaways == ()
    assert model.asked_to_repair == []


def test_key_points_are_translated_only_when_there_would_be_none() -> None:
    model = Spread(final=final(key_points=[FERRY]), repairs={FERRY: FERRY_IN_CHINESE})
    doc = summarise(model, lines=LONG)
    assert doc.result.key_points == (FERRY_IN_CHINESE,)
    assert model.asked_to_repair == [FERRY]


def test_a_final_line_that_cannot_be_translated_gives_up_chapters_as_before() -> None:
    model = Spread(
        final={"chapters": chapters_with(FERRY)}, repairs={FERRY: "澎湖每週日開放預約。"}
    )
    doc = summarise(model, lines=LONG)
    assert len(doc.result.chapters) == 1
    assert "週日" not in summarize.render_summary(doc)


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
    assert len(model.reduce_users) == ATTEMPTS and model.asked_to_repair == []


def test_a_reply_with_too_many_takeaways_is_still_asked_for_again_first() -> None:
    model = Spread(final=final(takeaways=[f"第{i}點建議。" for i in range(6)]))

    def second_time_right(messages: Sequence[Message], temperature: float) -> str:
        reply = model(messages, temperature)
        if len(model.reduce_users) == 2:
            model.final["takeaways"] = ["一點建議。"]
            return model(messages, temperature)
        return reply

    assert summarise(second_time_right, lines=LONG).result.takeaways == ("一點建議。",)


def test_an_english_talk_still_gives_up_its_chapters_as_before() -> None:
    model = Spread(final={"chapters": chapters_with("说明渡轮预约。")})
    lines = [
        Line(i * 4000, i * 4000 + 3500, "Today we talk about the library.") for i in range(100)
    ]
    doc = summarize.run(lines, model, "zh-TW", sleep=lambda _: None)
    assert len(doc.result.chapters) == 1
    assert not model.asked_to_repair
