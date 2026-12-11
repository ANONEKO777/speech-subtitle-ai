"""Correcting a finished translation with term lists: which lines the model is asked about, what
it is told, and which of its changes stand."""

from __future__ import annotations

import json
import threading
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_pipeline import SETTINGS, Fakes
from test_retranslate import Model
from test_retranslate import cues as retranslated

from backend.core import cue_edits, retranslate, term_fix
from backend.core.languages import get
from backend.core.model import Cue
from backend.core.pipeline import run
from backend.core.source_langs import get_source
from backend.core.subtitle_io import parse_subs, read_text_file
from backend.core.translate import GlossaryEntry
from backend.llm.ask import ReplyError
from backend.llm.client import Message

ZH = get("zh-TW")
JA = get_source("ja").toward(ZH)
EN = get_source("en").toward(ZH)

KING = (
    GlossaryEntry("デデデ大王", "帝帝帝大王", listed=True),
    GlossaryEntry("ワドルディ", "瓦豆魯迪", listed=True),
)


def _cues(*rows: tuple[str, str], lang: str = "ja") -> list[Cue]:
    return [Cue(i, i * 2000, i * 2000 + 1500, src, zh, lang) for i, (src, zh) in enumerate(rows)]


def _model(*answers: dict[int, str] | str, says: str = "yes") -> tuple[list[dict[str, Any]], Any]:
    """A model that gives `answers` in turn, the last one again and again, and answers every
    question whether a stretch is a term with `says`. The requests about lines it was sent are
    kept, the user part read as JSON."""
    asked: list[dict[str, Any]] = []
    replies = list(answers)

    def chat(messages: Sequence[Message], temperature: float) -> str:
        body = json.loads(messages[1]["content"])
        if "questions" in body:
            if says not in ("yes", "no"):
                return says
            told = [{"id": q["id"], "answer": says} for q in body["questions"]]
            return json.dumps({"answers": told}, ensure_ascii=False)
        asked.append({"system": messages[0]["content"], **body})
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, str):
            return reply
        lines = [{"id": i, "text": text} for i, text in reply.items()]
        return json.dumps({"lines": lines}, ensure_ascii=False)

    return asked, chat


def _fixes(report: term_fix.FixReport) -> list[tuple[int, str, str]]:
    """The changes `report` made, not the ones it only offers."""
    return [(f.cue_id, f.before, f.after) for f in report.fixes if not f.suggested]


def _offered(report: term_fix.FixReport) -> list[tuple[int, str, str]]:
    return [(f.cue_id, f.before, f.after) for f in report.fixes if f.suggested]


def _questions(cues: list[Cue], entries: Sequence[GlossaryEntry] = KING) -> list[dict[str, Any]]:
    """The questions a correction of `cues` asks the model, whether a stretch is a term."""
    asked: list[dict[str, Any]] = []

    def chat(messages: Sequence[Message], temperature: float) -> str:
        body = json.loads(messages[1]["content"])
        if "questions" in body:
            asked.extend(body["questions"])
            told = [{"id": q["id"], "answer": "no"} for q in body["questions"]]
            return json.dumps({"answers": told})
        return json.dumps(
            {"lines": [{"id": ln["id"], "text": ln["translation"]} for ln in body["lines"]]}
        )

    term_fix.correct(cues, entries, chat, ZH, JA, sleep=lambda s: None)
    return asked


def _correct(cues: list[Cue], chat: Any, **kw: Any) -> term_fix.FixReport:
    return term_fix.correct(cues, KING, chat, ZH, JA, sleep=lambda s: None, **kw)


def test_a_miss_whose_talk_says_the_term_is_asked_about_then_told_what_to_replace() -> None:
    cues = _cues(
        ("デデデ大王が来た。デデデ大王は笑った。", "帝帝帝大王來了。德德大王笑了。"),
        ("デデデ大王だ。", "德德大王！"),
        ("魔王が来た。", "魔王來了。"),
    )
    asked, chat = _model({0: "帝帝帝大王來了。帝帝帝大王笑了。", 1: "帝帝帝大王！"})

    report = _correct(cues, chat)

    assert _questions(cues) == [
        {
            "id": 0,
            "source": "デデデ大王が来た。デデデ大王は笑った。",
            "translation": "帝帝帝大王來了。⟦德德大王⟧笑了。",
            "stretch": "德德大王",
            "in_source": ["デデデ大王", "デデデ大王"],
        },
        {
            "id": 0,
            "source": "デデデ大王だ。",
            "translation": "⟦德德大王⟧！",
            "stretch": "德德大王",
            "in_source": ["デデデ大王"],
        },
    ]
    assert asked[0]["lines"] == [
        {
            "id": 0,
            "translation": "帝帝帝大王來了。德德大王笑了。",
            "replace": [{"wrong": "德德大王", "with": "帝帝帝大王"}],
        },
        {
            "id": 1,
            "translation": "德德大王！",
            "replace": [{"wrong": "德德大王", "with": "帝帝帝大王"}],
        },
    ]
    assert _fixes(report) == [
        (0, "帝帝帝大王來了。德德大王笑了。", "帝帝帝大王來了。帝帝帝大王笑了。"),
        (1, "德德大王！", "帝帝帝大王！"),
    ]
    assert report.looked == 2


@pytest.mark.parametrize(
    "reply",
    [
        "帝帝帝大王來了。帝帝帝大王笑了。帝帝帝大王",
        "帝帝帝大王走了。帝帝帝大王笑了。",
        "帝帝帝大王來了。德德大王笑了。",
        "帝帝帝大王來了。",
        "帝帝帝大王回來了，帝帝帝大王開心地笑了。",
    ],
)
def test_a_model_line_that_does_more_or_less_than_told_gives_way_to_the_plain_replacement(
    reply: str,
) -> None:
    cues = _cues(("デデデ大王が来た。デデデ大王は笑った。", "帝帝帝大王來了。德德大王笑了。"))
    _, chat = _model({0: reply})

    report = _correct(cues, chat)

    assert [f.after for f in report.fixes] == ["帝帝帝大王來了。帝帝帝大王笑了。"]


def test_grammar_right_next_to_the_term_may_change() -> None:
    king = (GlossaryEntry("デデデ大王", "King Dedede", listed=True),)
    cues = _cues(("デデデ大王が来た。", "The King Dedee came."), lang="ja")
    _, chat = _model({0: "King Dedede came."})

    report = term_fix.correct(cues, king, chat, get("en"), JA, sleep=lambda s: None)

    assert [f.after for f in report.fixes] == ["King Dedede came."]


def test_when_the_model_says_yes_but_never_rewrites_the_stretch_is_replaced_as_it_stands() -> None:
    cues = _cues(("デデデ大王だ。", "德德大王！"))
    _, chat = _model("not json")

    report = _correct(cues, chat, retries=1)

    assert _fixes(report) == [(0, "德德大王！", "帝帝帝大王！")]
    assert (report.looked, report.unchecked) == (1, 0)


@pytest.mark.parametrize("says", ["no", "not json"])
def test_a_miss_the_model_does_not_confirm_is_only_offered(says: str) -> None:
    cues = _cues(("デデデ大王だ。", "德德大王！"))
    asked, chat = _model({0: "帝帝帝大王！"}, says=says)

    report = _correct(cues, chat, retries=1)

    assert _fixes(report) == [] and asked == []
    assert _offered(report) == [(0, "德德大王！", "帝帝帝大王！")]
    assert term_fix.apply(cues, report) == cues
    assert report.unchecked == (0 if says == "no" else 1)


def test_a_miss_whose_talk_does_not_say_the_term_is_only_offered_without_asking() -> None:
    cues = _cues(
        ("カービィが来た。", "德德大王來了。"),
        ("デデデ大王が来た。", "帝帝帝大王來了，德德大王也笑了。"),
    )
    asked, chat = _model({})

    report = _correct(cues, chat)

    assert asked == [] and report.looked == 0 and _fixes(report) == []
    assert _offered(report) == [
        (0, "德德大王來了。", "帝帝帝大王來了。"),
        (1, "帝帝帝大王來了，德德大王也笑了。", "帝帝帝大王來了，帝帝帝大王也笑了。"),
    ]


def test_the_model_is_told_how_the_talk_writes_a_misheard_term() -> None:
    king = (GlossaryEntry("King Dedede", "帝帝帝大王", listed=True),)
    cues = _cues(("King Didit arrives, and King Didit laughs.", "King Didit 來了。"), lang="en")

    (question,) = _questions(cues, king)

    assert question["stretch"] == "King Didit"
    assert "King Dedede" not in str(question) and "帝帝帝大王" not in question["translation"]
    assert question["in_source"] == ["King Didit", "King Didit"]


def test_a_line_takes_no_more_replacements_than_its_talk_says_the_term() -> None:
    cues = _cues(("デデデ大王が来た。", "德德大王來了，帝帝大王也笑了。"))
    _, chat = _model({0: "帝帝帝大王來了，帝帝大王也笑了。"})

    report = _correct(cues, chat)

    assert _fixes(report) == [
        (0, "德德大王來了，帝帝大王也笑了。", "帝帝帝大王來了，帝帝大王也笑了。")
    ]


GAME_EN = (
    GlossaryEntry("ユニティ", "Unity", listed=True),
    GlossaryEntry("カービィ", "Kirby", listed=True),
    GlossaryEntry("メタナイト", "Meta Knight", listed=True),
)


@pytest.mark.parametrize(
    "line",
    [
        "Unit tests come first.",
        "Kirkby is a small town in England.",
        "Mega Knight is another enemy.",
        "Metal Knights are different.",
    ],
)
def test_a_latin_look_alike_whose_talk_does_not_say_the_term_is_not_even_offered(
    line: str,
) -> None:
    cues = _cues(("テストを先に書きます。", line))
    asked, chat = _model({})

    report = term_fix.correct(cues, GAME_EN, chat, get("en"), JA, sleep=lambda s: None)

    assert report.fixes == () and asked == []


def test_a_term_the_person_listed_too_is_kept_and_a_near_word_is_left_alone() -> None:
    mine = (*KING, GlossaryEntry("デデ大王", "德德大王", listed=True))
    cues = _cues(("デデ大王が来た。", "德德大王來了。"), ("魔王が来た。", "魔王來了。"))
    asked, chat = _model({})

    report = term_fix.correct(cues, mine, chat, ZH, JA, sleep=lambda s: None, review=False)

    assert report.fixes == () and report.looked == 0 and asked == []


def test_a_review_does_not_write_over_what_another_enabled_list_wants() -> None:
    mine = (*KING, GlossaryEntry("Dede Daiou", "德德大王", listed=True))
    cues = _cues(("デデデ大王がまた来た。", "德德大王又來了。"))
    asked, chat = _model({0: "帝帝帝大王又來了。"})

    report = term_fix.correct(cues, mine, chat, ZH, JA, sleep=lambda s: None)

    assert [ln["id"] for ln in asked[0]["lines"]] == [0]
    assert report.fixes == ()


def test_the_run_after_a_translation_only_replaces_misses_and_skips_the_persons_edits() -> None:
    cues = _cues(
        ("デデデ大王が来た。", "德德大王來了。"),
        ("デデデ大王が来た。", "迪迪大王來了。"),
        ("デデデ大王は笑った。", "國王笑了。"),
    )
    asked, chat = _model({0: "帝帝帝大王來了。"})

    report = _correct(cues, chat, review=False, auto=True, skip={1})

    assert _fixes(report) == [(0, "德德大王來了。", "帝帝帝大王來了。")]
    assert report.auto and len(asked) == 1 and [ln["id"] for ln in asked[0]["lines"]] == [0]
    assert _offered(report) == []


def test_a_line_whose_talk_says_the_term_more_often_than_it_has_it_is_reviewed() -> None:
    cues = _cues(
        ("デデデ大王が来た。", "國王來了。"),
        ("デデデ大王が来た。", "帝帝帝大王來了。"),
        ("カービィは強い。", "卡比很強。"),
    )
    asked, chat = _model({0: "帝帝帝大王來了。"})

    report = _correct(cues, chat)

    assert [ln["id"] for ln in asked[0]["lines"]] == [0]
    assert '"デデデ大王" must be translated as "帝帝帝大王"' in asked[0]["system"]
    assert _fixes(report) == [(0, "國王來了。", "帝帝帝大王來了。")]


@pytest.mark.parametrize(
    ("term", "listed", "line", "reply"),
    [
        ("ライトマップ", "Lightmap", "Bake the lightmap.", "Bake the Lightmap."),
        ("リンク", "Link", "Click the link.", "Click Link."),
    ],
)
def test_a_correct_latin_translation_is_not_rewritten_for_its_capitals(
    term: str, listed: str, line: str, reply: str
) -> None:
    cues = _cues((f"{term}を見て。", line))
    asked, chat = _model({0: reply})

    report = term_fix.correct(
        cues, (GlossaryEntry(term, listed, listed=True),), chat, ZH, JA, sleep=lambda s: None
    )

    assert asked == [] and report.fixes == ()


@pytest.mark.parametrize(
    "reply",
    [
        "帝帝帝大王來了。帝帝帝大王",
        "帝帝帝大王走了。",
        "帝帝帝大王今天在公園裡快樂地跑來跑去。",
        "國王來了。帝帝帝大王",
    ],
)
def test_a_reviewed_change_that_adds_a_term_twice_or_changes_another_word_is_not_kept(
    reply: str,
) -> None:
    cues = _cues(("デデデ大王が来た。", "國王來了。"))
    _, chat = _model({0: reply})

    assert _correct(cues, chat).fixes == ()


@pytest.mark.parametrize(
    ("before", "reply"),
    [
        ("他說了些話。", "他說了些話帝帝帝大王。"),
        ("魔王和他的手下都來了。", "帝帝帝大王來了。"),
    ],
)
def test_a_reviewed_change_that_adds_the_term_on_or_puts_it_for_a_clause_is_not_kept(
    before: str, reply: str
) -> None:
    cues = _cues(("デデデ大王が何か言った。", before))
    _, chat = _model({0: reply})

    assert _correct(cues, chat).fixes == ()


def test_a_misheard_name_in_the_talk_brings_its_line_to_review() -> None:
    dee = (GlossaryEntry("Waddle Dee", "瓦豆魯迪", listed=True),)
    cues = _cues(("Waldo D runs home", "瓦爾多D跑回家"), lang="en")
    asked, chat = _model({0: "瓦豆魯迪跑回家"})

    report = term_fix.correct(cues, dee, chat, ZH, EN, sleep=lambda s: None)

    assert len(asked) == 1
    assert _fixes(report) == [(0, "瓦爾多D跑回家", "瓦豆魯迪跑回家")]


def test_a_latin_rendering_of_a_misheard_name_is_replaced_with_the_spaces_around_it() -> None:
    dee = (GlossaryEntry("Waddle Dee", "瓦豆魯迪", listed=True),)
    cues = _cues(
        ("He asks Kirby for help, and Waldo D follows", "他請 Kirbi 輔助，而 Waldo D 則跟著他們。"),
        lang="en",
    )
    _, chat = _model({0: "他請 Kirbi 輔助，而瓦豆魯迪則跟著他們。"})

    report = term_fix.correct(cues, dee, chat, ZH, EN, sleep=lambda s: None)

    assert [f.after for f in report.fixes] == ["他請 Kirbi 輔助，而瓦豆魯迪則跟著他們。"]


def test_review_replies_that_stay_broken_leave_the_lines_as_they_were_and_are_counted() -> None:
    cues = _cues(("デデデ大王が来た。", "國王來了。"))
    _, chat = _model("not json")

    report = _correct(cues, chat, retries=1)

    assert report.fixes == () and (report.looked, report.unchecked) == (1, 1)


def test_a_reviewed_fix_that_fails_the_translate_checks_is_asked_again() -> None:
    cues = _cues(("デデデ大王が来た。", "國王が來了。"))
    _, chat = _model({0: "帝帝帝大王が來了。"}, {0: "帝帝帝大王來了。"})

    assert [f.after for f in _correct(cues, chat).fixes] == ["帝帝帝大王來了。"]


@pytest.mark.parametrize(
    "reply",
    ["帝帝帝大王,卡比生氣了。", "帝帝帝大王和卡比生氣了。", "卡比生氣了。帝帝帝大王"],
)
def test_a_review_does_not_put_in_a_name_the_line_lacked(reply: str) -> None:
    mine = (*KING, GlossaryEntry("カービィ", "卡比", listed=True))
    cues = _cues(("デデデ大王が怒った。", "他生氣了。"))
    _, chat = _model({0: reply})

    assert term_fix.correct(cues, mine, chat, ZH, JA, sleep=lambda s: None).fixes == ()


def test_a_review_may_add_a_particle_beside_the_term() -> None:
    cues = _cues(("デデデ大王が怒った。", "他生氣了。"))
    _, chat = _model({0: "帝帝帝大王的生氣了。"})

    assert [f.after for f in _correct(cues, chat).fixes] == ["帝帝帝大王的生氣了。"]


def test_a_reply_missing_a_line_is_rejected() -> None:
    with pytest.raises(ReplyError, match="missing ids"):
        term_fix._replies(  # pyright: ignore[reportPrivateUsage]
            json.dumps({"lines": [{"id": 0, "text": "帝帝帝大王來了。"}]}), [0, 1]
        )


def test_a_line_translated_again_replaces_its_old_fix_in_the_review() -> None:
    old = term_fix.FixReport(
        (term_fix.TermFix(1, "a", "b", ("t",)), term_fix.TermFix(2, "c", "d", ("t",))), 2, 0, 1
    )
    new = term_fix.FixReport(
        (term_fix.TermFix(2, "e", "f", ("t",), suggested=True),), 1, 0, 5, auto=True
    )

    both = term_fix.merged(old, new, {2})

    assert [(f.cue_id, f.after, f.suggested) for f in both.fixes] == [
        (1, "b", False),
        (2, "f", True),
    ]
    assert (both.looked, both.made_at_ms, both.auto) == (3, 5, False)


def _yes(body: dict[str, Any]) -> str:
    """The answer of a model that takes every stretch it is asked about for the term."""
    told = [{"id": q["id"], "answer": "yes"} for q in body["questions"]]
    return json.dumps({"answers": told})


class _Fixing(Fakes):
    """The pipeline's fakes, whose model takes every stretch it is asked about for the term and
    returns a term fix request's lines as they were."""

    def translate(self, messages: Sequence[Message], temperature: float) -> str:
        body = json.loads(messages[1]["content"])
        if "questions" in body:
            return _yes(body)
        if "lines" not in body:
            return Fakes.translate(self, messages, temperature)
        lines = [{"id": ln["id"], "text": ln["translation"]} for ln in body["lines"]]
        return json.dumps({"lines": lines}, ensure_ascii=False)


def test_a_translation_with_term_lists_on_replaces_misses_as_the_persons_corrections(
    tmp_path: Path,
) -> None:
    video, folder = tmp_path / "talk.mp4", tmp_path / "project"
    video.write_bytes(b"not a real video")
    near = GlossaryEntry("LibriVox", "譯譯甲", listed=True)
    settings = replace(SETTINGS, glossary=(*SETTINGS.glossary, near))

    run(video, folder, settings, _Fixing().ports())

    lang = settings.lang
    report = term_fix.read_report(folder, lang)
    cues = {c.id: c for c in parse_subs(read_text_file(folder / lang.files.subs))}
    assert report is not None and report.auto
    changed = [f for f in report.fixes if not f.suggested]
    offered = [f for f in report.fixes if f.suggested]
    assert changed and offered
    assert all(cues[f.cue_id].zh == f.after and "譯譯甲" in f.after for f in changed)
    assert all("LibriVox" in cues[f.cue_id].src for f in changed)
    assert all(
        cues[f.cue_id].zh == f.before and "LibriVox" not in cues[f.cue_id].src for f in offered
    )
    assert {c.id for c in cue_edits.edited(folder, lang)} == {f.cue_id for f in changed}


def test_a_line_translated_again_with_term_lists_on_gets_its_misses_replaced() -> None:
    model = Model()

    def reply(messages: Sequence[Message]) -> str:
        body = json.loads(messages[1]["content"])
        if "questions" in body:
            return _yes(body)
        if "lines" in body:
            lines = [{"id": ln["id"], "text": ln["translation"]} for ln in body["lines"]]
            return json.dumps({"lines": lines}, ensure_ascii=False)
        out = [{"id": e["id"], "zh": "德德大王來了。"} for e in body["translate"]]
        return json.dumps({"translations": out}, ensure_ascii=False)

    model.reply = reply
    king = GlossaryEntry("Sentence", "帝帝帝大王", listed=True)
    settings = replace(SETTINGS, glossary=(*SETTINGS.glossary, king))
    saved: list[list[Cue]] = []

    outcome = retranslate.run(
        lambda: retranslated("第零句。", "第一句。"),
        saved.append,
        model.open_llm,
        settings,
        [1],
        seed=1,
        cancel=threading.Event(),
        progress=lambda step, done, total, cue: None,
    )

    assert [c.zh for c in saved[0]] == ["第零句。", "帝帝帝大王來了。"]
    assert outcome.terms is not None
    assert _fixes(outcome.terms) == [(1, "德德大王來了。", "帝帝帝大王來了。")]


@pytest.mark.parametrize(
    ("term", "listed", "talk", "line", "reply"),
    [
        (
            "ユニティ",
            "Unity",
            "ユニティを使った。",
            "We used Unite in the community.",
            "We used Unity in the community.",
        ),
        (
            "ユニティ",
            "Unity",
            "ユニティを逃した。",
            "We lost the opportunity of Unite.",
            "We lost the opportunity of Unity.",
        ),
        ("Lnk", "Link", "Click Lnk.", "Click the blink Lnk.", "Click the blink Link."),
    ],
)
def test_a_latin_term_inside_a_longer_word_is_not_a_translation_the_line_has(
    term: str, listed: str, talk: str, line: str, reply: str
) -> None:
    cues = _cues((talk, line))
    _, chat = _model({0: reply})

    report = term_fix.correct(
        cues, (GlossaryEntry(term, listed, listed=True),), chat, ZH, JA, sleep=lambda s: None
    )

    assert _fixes(report) == [(0, line, reply)]


def test_a_review_may_change_a_japanese_particle_beside_the_term() -> None:
    cues = _cues(("Dedede came.", "大王来た。"), lang="en")
    _, chat = _model({0: "デデデ大王が来た。"})

    report = term_fix.correct(
        cues,
        (GlossaryEntry("Dedede", "デデデ大王", listed=True),),
        chat,
        get("ja"),
        EN,
        sleep=lambda s: None,
    )

    assert _fixes(report) == [(0, "大王来た。", "デデデ大王が来た。")]
