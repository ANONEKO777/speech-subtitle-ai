"""Mandarin as the language of a video: the Traditional characters its cues are written in, the two
languages it translates into, where its lines break, and which speech engine hears it."""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from test_pipeline import SETTINGS, Fakes
from test_resolve import REGISTRY, install
from test_translate import completion, send, serve

from backend.api.jobs import JobBody
from backend.core import fonts, summarize, translate
from backend.core.jobs import JobOptions
from backend.core.languages import get
from backend.core.model import Cue, Segment, Word
from backend.core.pipeline import STEPS, Cancelled, Settings, derive_key, run
from backend.core.queue_store import options_from_json, options_json
from backend.core.segmenter import CueRules, to_cues
from backend.core.source_langs import CHINESE_SOURCE, JAPANESE_SOURCE, default_target
from backend.core.subtitle_io import parse_subs, read_text_file
from backend.core.translate import GlossaryEntry
from backend.core.unspaced import CHINESE, break_costs
from backend.core.zh_script import traditional
from backend.engines.crispasr import ENGINE_ID as CRISPASR_ID
from backend.engines.table import engine_paths
from backend.engines.whispercpp import ENGINE_ID as WHISPERCPP_ID
from backend.llm.ask import ReplyError
from backend.llm.client import Message
from backend.manager.hardware import Hardware
from backend.manager.profiles import LLAMA_CPU_RUNTIME, WHISPER_CPU_RUNTIME
from backend.manager.resolve import Request, resolve
from backend.manager.storage import Storage

ZH = CHINESE_SOURCE
JA = get("ja")
EN = get("en")
BIG_GPU = Hardware("NVIDIA GeForce RTX 3090", 24564, "596.36", 65536, 500_000)
SMALL_GPU = Hardware("NVIDIA GeForce RTX 3060 Ti", 8192, "596.36", 65536, 500_000)


def words(text: str, step_ms: int = 200) -> list[Word]:
    return [Word(char, i * step_ms, (i + 1) * step_ms) for i, char in enumerate(text)]


def test_a_chinese_video_is_translated_into_english_when_no_language_is_named() -> None:
    assert default_target("zh") == "en"
    assert Request(source_lang="zh").target_lang == "en"
    assert JobBody(source_lang="zh").options().target_lang == "en"
    assert JobOptions("auto", "m", None, False, (), False, 8, source_lang="zh").target_lang == "en"
    assert Settings("e", "a", "v", "l", source_lang="zh").target_lang == "en"


def test_a_chinese_video_translates_into_english_and_japanese_only() -> None:
    assert [lang.code for lang in ZH.supported_targets()] == ["en", "ja"]
    assert ZH.experimental(JA) and not ZH.experimental(EN)
    with pytest.raises(ValueError, match="into en, ja"):
        Settings("e", "a", "v", "l", source_lang="zh", target_lang="zh-TW")


@pytest.mark.parametrize(
    ("recognised", "written"),
    [
        ("台风来了", "颱風來了"),
        ("台湾的软件", "台灣的軟件"),
        ("柜台在后面", "櫃檯在後面"),
        ("臺灣大學", "臺灣大學"),
        ("我們已經知道這個問題", "我們已經知道這個問題"),
        ("open源代码 2,000个", "open源代碼 2,000個"),
    ],
)
def test_recognised_text_is_written_in_traditional_characters_with_the_same_words(
    recognised: str, written: str
) -> None:
    assert traditional([recognised]) == [written]


def test_a_word_cut_across_two_pieces_is_converted_as_one_word() -> None:
    assert traditional(["我的头", "发很长"]) == ["我的頭", "髮很長"]
    assert traditional(["", "发展", ""]) == ["", "發展", ""]


class ChineseTalk(Fakes):
    """The usual fakes, with a model that answers a Chinese talk in English."""

    def translate(self, messages: Sequence[Message], temperature: float) -> str:
        asked = json.loads(messages[1]["content"])["translate"]
        return json.dumps(
            {
                "translations": [
                    {
                        "id": entry["id"],
                        "text": " ".join(
                            f"{mark}we talk about the software"
                            for mark in re.findall(r"\[\[\d+\]\]", entry["zh"]) or [""]
                        ).strip(),
                    }
                    for entry in asked
                ]
            }
        )


def chinese_run(tmp_path: Path, text: str, **settings: Any) -> tuple[str, str]:
    chosen = Settings(SETTINGS.asr_engine, "a", "v", "l", source_lang="zh", **settings)
    folder = tmp_path / "p"
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"video")
    run(video, folder, chosen, ChineseTalk(words=words(text)).ports())
    cues = parse_subs(read_text_file(folder / "subs.zh.json"))
    return "".join(cue.src.replace("\n", "") for cue in cues), read_text_file(
        folder / "segments.json"
    )


def test_the_chinese_line_is_traditional_and_the_recognised_words_are_kept_as_they_were(
    tmp_path: Path,
) -> None:
    said, recognised = chinese_run(tmp_path, "我们开发软件。")
    assert said == "我們開發軟件。"
    assert "开" in recognised and "開" not in recognised


def test_the_recognisers_own_characters_can_be_kept(tmp_path: Path) -> None:
    said, _ = chinese_run(tmp_path, "我们开发软件。", keep_script=True)
    assert said == "我们开发软件。"


def segment_key(settings: Settings) -> str:
    spec = STEPS[3]
    return derive_key(spec, settings, "v", {need: "k" for need in spec.needs})


def test_keeping_the_script_cuts_a_chinese_video_again_and_leaves_other_videos_alone() -> None:
    zh = Settings("e", "a", "v", "l", source_lang="zh")
    kept = Settings("e", "a", "v", "l", source_lang="zh", keep_script=True)
    assert segment_key(zh) != segment_key(kept)
    for source in ("en", "ja"):
        assert segment_key(Settings("e", "a", "v", "l", source_lang=source)) == segment_key(
            Settings("e", "a", "v", "l", source_lang=source, keep_script=True)
        )


@pytest.mark.parametrize(
    ("source", "key"),
    [
        ("en", "d83dc8d2ab15e74003cfde673bfe67e0"),
        ("ja", "b84c673c66e4ba245d42c76be1f0548e"),
        ("ja+en", "09ac5d8a176230556a8fd6a06d330719"),
    ],
)
def test_a_project_made_before_chinese_keeps_its_cues(source: str, key: str) -> None:
    """The keys the release before Chinese gave these settings. A change of them cuts every
    English and Japanese project again."""
    assert segment_key(Settings("e", "a", "v", "l", source_lang=source)) == key


def lines(text: str) -> list[str]:
    parts = words(text)
    said = Segment(text, 0, parts[-1].end_ms, tuple(parts))
    return [line for cue in to_cues([said], ZH.cues, "zh") for line in cue.src.split("\n")]


@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("今天我們想要跟大家分享的內容很多但是時間非常有限", "今天我們想要跟大家分享的內容很多"),
        ("这个系统的设计非常简单所以任何一个人都可以马上使用它", "这个系统的设计非常简单"),
        (
            "你覺得這樣的做法真的可以解決問題嗎我個人是比較懷疑的",
            "你覺得這樣的做法真的可以解決問題嗎",
        ),
    ],
)
def test_a_long_chinese_sentence_breaks_where_a_clause_starts_or_ends(
    text: str, first: str
) -> None:
    broken = lines(text)
    assert broken[0] == first, broken


def cheapest_cut(text: str) -> str:
    costs = break_costs(words(text), CHINESE)
    best = min(range(len(text) - 1), key=lambda i: costs[i])
    return text[: best + 1]


def test_a_cut_is_not_made_inside_a_chinese_word_or_before_a_particle() -> None:
    costs = break_costs(words("他说我们的书"), CHINESE)
    before_women, inside_women, before_de, after_de = costs[1:5]
    assert inside_women > before_women
    assert before_de > after_de
    assert cheapest_cut("很好但是不行") == "很好"


def test_the_japanese_costs_do_not_read_the_chinese_words() -> None:
    text = words("今日はとても良い天気ですが明日は雨になるそうです但是")
    assert break_costs(text) == break_costs(text, None)
    assert JAPANESE_SOURCE.cues == CueRules(max_line_chars=40, unspaced=True, max_cps=14.0)


def check(target: str, translation: str, source: str) -> None:
    lang = get(target)
    translate._check_text(lang, 1, translation, source, ZH.toward(lang))  # pyright: ignore[reportPrivateUsage]


SOURCE = "我們今天要介紹一個新的系統"


@pytest.mark.parametrize(
    ("translation", "problem"),
    [
        ("今天我们要介绍一个新系统", "Chinese characters Japanese does not write"),
        ("今天介紹新系統内容", "still Chinese"),
        ("系統功能介紹", "still Chinese"),
        ("We introduce a system", "is not translated into Japanese"),
    ],
)
def test_a_japanese_reply_that_is_still_chinese_is_refused(translation: str, problem: str) -> None:
    with pytest.raises(ReplyError, match=problem):
        check("ja", translation, SOURCE)


@pytest.mark.parametrize(
    ("translation", "source"),
    [
        ("今日は新しいシステムを紹介します。", SOURCE),
        ("東京大学", "東京大學"),
        ("以上。", "以上"),
        ("𠮟られた生徒の話です。", SOURCE),
        ("販売形態、特徴", "銷售形態和特徵介紹"),
        ("発売記念公演", "發售紀念公演活動"),
    ],
)
def test_a_japanese_reply_is_accepted(translation: str, source: str) -> None:
    check("ja", translation, source)


def test_an_english_reply_may_not_keep_chinese() -> None:
    check("en", "Today we introduce a new system.", SOURCE)
    with pytest.raises(ReplyError, match="Chinese|characters"):
        check("en", "Today we introduce 系統.", SOURCE)


def test_chinese_marks_in_an_english_reply_become_english_marks() -> None:
    english = ZH.toward(EN)
    assert english.clean("First（the plan），then《Journey》？") == (
        'First (the plan), then"Journey"?'
    )
    assert english.clean("Two  spaces stay") == "Two  spaces stay"
    assert ZH.toward(JA).clean("まず，次に、") == "まず、次に、"


def test_a_mark_left_alone_where_a_filler_was_taken_out_moves_back_to_its_word() -> None:
    def cleaned(reply: str) -> str:
        return ZH.toward(EN).clean(EN.clean(reply, ""))

    assert cleaned("The shop opens at nine uh.") == "The shop opens at nine."
    assert cleaned("Do you take cards hmm?") == "Do you take cards?"
    assert cleaned("We use .NET and C++ , mostly") == "We use .NET and C++, mostly"
    assert cleaned("Nothing to change here.") == "Nothing to change here."


def test_a_hesitation_sound_is_taken_out_of_a_japanese_cue_that_says_more() -> None:
    clean = ZH.toward(JA).clean
    assert clean("うん、明日は雨です。") == "明日は雨です。"
    assert clean("駅前の店とええと、公園の近く、") == "駅前の店と公園の近く、"
    assert clean("予約が必要ええと。") == "予約が必要。"
    assert clean("それは、あの、図書館です。ええ、そうです。") == "それは、図書館です。そうです。"
    for said in (
        "ええと、",
        "うん。",
        "はい、そうん、です",
        "あの建物はふうん、と鳴る",
        "いいえ、違います",
    ):
        assert clean(said) == said


def summary_note_problem(target: str, text: str) -> str | None:
    return ZH.toward(get(target)).problem(text)


def test_a_summary_note_left_in_chinese_is_refused_and_a_name_in_it_is_not() -> None:
    assert summary_note_problem("en", "The speaker introduces 黑神話 to the audience.") is None
    assert summary_note_problem("en", "講者介紹了一個新的系統架構") is not None
    assert summary_note_problem("ja", "大規模言語モデルの活用事例") is None
    assert summary_note_problem("ja", "大型語言模型應用案例分享與經驗") is not None


@pytest.mark.parametrize("target", ["en", "ja"])
def test_the_prompts_of_a_chinese_video_are_filled(target: str) -> None:
    lang = get(target)
    source = ZH.toward(lang)
    prompt = translate.system_prompt_template(lang, source)
    assert (
        '"zh": "' in prompt
        and "Chinese" in prompt
        and "<<" not in prompt.replace(translate.GLOSSARY_MARK, "")
    )
    notes = (Path("backend/core/prompts") / source.summary_map).read_text(encoding="utf-8")
    for mark, text in source.summary_marks.items():
        notes = notes.replace(mark, text)
    assert "Mandarin" in notes and "<<" not in notes


@pytest.mark.parametrize("said", ["這座橋的模型用虛幻引擎算圖", "这座桥的模型用虚幻引擎算图"])
@pytest.mark.parametrize("target", ["en", "ja"])
def test_a_name_chinese_spells_its_own_way_is_given_to_the_model(said: str, target: str) -> None:
    lang = get(target)
    cues = [Cue(1, 0, 1000, said, lang="zh")]
    batch = translate.plan_batches(cues, source=ZH)[0]
    request = translate.build_request(cues, batch, lang=lang, source=ZH.toward(lang))
    assert "Unreal Engine" in request.messages[0]["content"]


def install_qwen(storage: Storage) -> None:
    found = engine_paths(CRISPASR_ID, storage, registry=REGISTRY)
    for path in (found.binary, found.model, found.aligner):
        assert path is not None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")


def engine_of(tmp_path: Path, hardware: Hardware, **asked: Any) -> str:
    asked.setdefault("source_lang", "zh")
    request = Request(user_data=tmp_path, **asked)
    return resolve(request, tmp_path / "p", lambda: hardware)[0].asr_engine


def test_a_chinese_video_is_heard_by_qwen3_where_the_24gb_profile_has_it(tmp_path: Path) -> None:
    storage = install(tmp_path)
    assert engine_of(tmp_path, BIG_GPU) == WHISPERCPP_ID
    install_qwen(storage)
    assert engine_of(tmp_path, BIG_GPU) == CRISPASR_ID
    assert engine_of(tmp_path, SMALL_GPU) == WHISPERCPP_ID
    assert engine_of(tmp_path, BIG_GPU, engine="whispercpp") == WHISPERCPP_ID


def test_a_chinese_job_on_the_cpu_is_heard_by_whisper(tmp_path: Path) -> None:
    storage = install(tmp_path)
    install_qwen(storage)
    runtime = REGISTRY.runtimes[WHISPER_CPU_RUNTIME]
    program = storage.runtime_dir(runtime) / (runtime.executable or "")
    program.parent.mkdir(parents=True, exist_ok=True)
    program.write_bytes(b"x")
    llama = REGISTRY.runtimes[LLAMA_CPU_RUNTIME]
    server = storage.runtime_dir(llama) / (llama.executable or "")
    server.parent.mkdir(parents=True, exist_ok=True)
    server.write_bytes(b"x")
    assert engine_of(tmp_path, BIG_GPU, cpu=True) == WHISPERCPP_ID


@pytest.mark.parametrize("source", ["en", "ja"])
def test_other_videos_are_heard_by_whisper_without_a_look_at_the_hardware(
    tmp_path: Path, source: str
) -> None:
    install_qwen(install(tmp_path))

    def look() -> Hardware:
        raise AssertionError("the hardware was looked at")

    automatic, _ = resolve(Request(user_data=tmp_path, source_lang=source), tmp_path / "p", look)
    named, _ = resolve(
        Request(user_data=tmp_path, source_lang=source, engine="whispercpp"), tmp_path / "p", look
    )
    assert (automatic.asr_engine, automatic.asr_identity) == (WHISPERCPP_ID, named.asr_identity)


@pytest.mark.parametrize(("keep", "term"), [(False, "軟件"), (True, "软件")])
def test_a_glossary_term_is_put_in_the_characters_the_talk_is_written_in(
    tmp_path: Path, keep: bool, term: str
) -> None:
    install(tmp_path)
    request = Request(
        user_data=tmp_path,
        source_lang="zh",
        glossary=(GlossaryEntry("软件", "software"),),
        keep_script=keep,
    )
    settings, _ = resolve(request, tmp_path / "p", lambda: SMALL_GPU)
    assert settings.glossary[-1] == GlossaryEntry(term, "software")
    assert settings.keep_script is keep


def covering(**families: str) -> fonts.Lookup:
    """A machine with the named fonts, each lacking the characters given."""

    def system(chars: Any) -> Any:
        wanted = set(chars)

        def lookup(family: str) -> tuple[Path, set[str]] | None:
            lacks = families.get(family.replace(" ", "_"))
            return None if lacks is None else (Path(family), wanted & set(lacks))

        return lookup

    return system


def test_burned_in_chinese_takes_a_chinese_font_that_has_every_character() -> None:
    cues = [Cue(1, 0, 1000, "软件和軟體", lang="zh")]
    assert fonts.burn_font(cues, covering(Microsoft_JhengHei="", Arial="")) == "Microsoft JhengHei"
    both = covering(Microsoft_JhengHei="软", Microsoft_YaHei="")
    assert fonts.burn_font(cues, both) == "Microsoft YaHei"


def test_a_machine_with_no_chinese_font_is_told_so_in_chinese_terms() -> None:
    cues = [Cue(1, 0, 1000, "軟體", lang="zh")]
    with pytest.raises(fonts.FontMissing, match="no font that can show Chinese subtitles"):
        fonts.burn_font(cues, covering())
    assert fonts.fonts_for(ZH.fonts, "darwin") == ("Heiti TC", "Heiti SC")


class NeverRight(ChineseTalk):
    """A model whose replies never pass, with the job cancelled while it writes the first one."""

    stop: threading.Event | None = None
    replies: int = 0

    def translate(self, messages: Sequence[Message], temperature: float) -> str:
        assert self.stop is not None
        self.stop.set()
        self.replies += 1
        return "not json"


def test_a_cancelled_job_asks_the_model_nothing_more_after_a_rejected_reply(
    tmp_path: Path,
) -> None:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"video")
    fakes = NeverRight(words=words("我们开发软件。"))
    fakes.stop = threading.Event()
    settings = Settings(SETTINGS.asr_engine, "a", "v", "l", source_lang="zh")
    with pytest.raises(Cancelled):
        run(video, tmp_path / "p", settings, fakes.ports(), cancel=fakes.stop)
    assert fakes.replies == 1


@pytest.mark.parametrize(("source", "cap"), [("zh", 2048), ("en", None), ("ja", None)])
def test_only_a_chinese_talk_caps_the_length_of_a_translation_reply(
    tmp_path: Path, source: str, cap: int | None
) -> None:
    install(tmp_path)
    with serve(lambda h, b: send(h, 200, completion("{}"))) as server:
        request = Request(user_data=tmp_path, source_lang=source, llm=server.url, llm_model="m")
        _, ports = resolve(request, tmp_path / "p", lambda: SMALL_GPU)
        with ports.open_llm(threading.Event()) as session:
            session.translate([{"role": "user", "content": "hi"}], 0.0)
    assert server.requests[0][1].get("max_tokens") == cap


READ_BY_THE_RELEASE_BEFORE_CHINESE = {
    "engine",
    "llm",
    "llm_model",
    "cpu",
    "glossary",
    "summary_en",
    "batch_size",
    "target_lang",
    "source_lang",
}


@pytest.mark.parametrize("source", ["en", "ja", "ja+en"])
def test_a_queued_job_can_still_be_read_after_going_back_a_release(source: str) -> None:
    row = options_json(JobBody(source_lang=source).options())
    stored = json.loads(row)
    assert set(stored) == READ_BY_THE_RELEASE_BEFORE_CHINESE
    assert stored["engine"] == "whispercpp"
    assert options_from_json(row) == JobBody(source_lang=source).options()


def test_a_queued_chinese_job_keeps_its_choices() -> None:
    options = JobBody(source_lang="zh", keep_script=True).options()
    assert options_from_json(options_json(options)) == options
    assert options.engine == "auto"
    assert Request(source_lang="zh").engine == "auto"


def note_chat(note: str, written: str) -> Any:
    """A model that writes `note` as the one note of a part, however often it is told not to, and
    a summary in `written` from it."""

    def chat(messages: Sequence[Message], temperature: float) -> str:
        if messages[1]["content"].startswith("Part "):
            return json.dumps({"topic": written, "points": [{"at": "00:00", "text": note}]})
        return json.dumps(
            {
                "one_liner": written,
                "chapters": [{"at": "00:00", "title": written, "summary": written}],
                "key_points": [written],
                "takeaways": [],
            }
        )

    return chat


def summary_of(target: str, note: str, written: str, source: Any = ZH) -> summarize.SummaryDoc:
    return summarize.run(
        [summarize.Line(0, 4000, "今天介紹一張新的專輯")],
        note_chat(note, written),
        target,
        source=source.toward(get(target)),
    )


JA_WRITTEN = "新しいアルバムを紹介した話です。"
EN_WRITTEN = "The talk introduces a new album."


@pytest.mark.parametrize(
    ("target", "note", "written"),
    [
        ("ja", "話し手はアルバム『你好嗎我的朋友』を紹介しました。", JA_WRITTEN),
        (
            "en",
            "The speaker introduces the album 《你好嗎我的朋友》 and why it was made.",
            EN_WRITTEN,
        ),
    ],
)
def test_a_note_that_keeps_a_chinese_title_gives_a_summary_marked_as_degraded(
    target: str, note: str, written: str
) -> None:
    doc = summary_of(target, note, written)
    assert doc.result.degraded and not doc.gaps
    assert doc.result.one_liner == written


@pytest.mark.parametrize(
    ("target", "note", "written"),
    [
        ("ja", "话说这张专辑是关于你和我的朋友们的故事。", JA_WRITTEN),
        ("ja", "这张专辑の名字是你好吗我的朋友。", JA_WRITTEN),
        ("en", "這張專輯講的是你和我的朋友們的故事", EN_WRITTEN),
        ("en", "這張 album 講的是你和我的朋友們的故事", EN_WRITTEN),
    ],
)
def test_a_note_written_in_chinese_is_never_kept(target: str, note: str, written: str) -> None:
    with pytest.raises(summarize.SummaryError):
        summary_of(target, note, written)


@pytest.mark.parametrize(("target", "written"), [("en", EN_WRITTEN), ("ja", JA_WRITTEN)])
def test_every_note_a_chinese_talk_is_asked_for_reaches_its_summary(
    target: str, written: str
) -> None:
    said = "這間圖書館只有兩位館員，藏書大約八千本。"
    lines = [summarize.Line(i * 4000, i * 4000 + 3500, said) for i in range(15)]
    asked_for: list[str] = []
    summarised_from: list[str] = []

    def chat(messages: Sequence[Message], temperature: float) -> str:
        user = messages[1]["content"]
        if user.startswith("Part "):
            asked_for.extend(re.findall(r"\d\d:\d\d", user.split("these times:")[1].split("\n")[0]))
            points = [{"at": time, "text": written} for time in asked_for]
            return json.dumps({"topic": written, "points": points})
        summarised_from.extend(re.findall(r"^\[(\d\d:\d\d)\]", user, re.MULTILINE))
        return note_chat(written, written)(messages, temperature)

    summarize.run(lines, chat, target, source=ZH.toward(get(target)))
    assert len(asked_for) > 1
    assert len(summarised_from) == len(asked_for)


def test_a_japanese_talk_keeps_no_note_that_broke_the_check() -> None:
    with pytest.raises(summarize.SummaryError):
        summary_of("en", "The speaker introduces ひらがな here.", EN_WRITTEN, JAPANESE_SOURCE)


def test_a_degraded_note_is_still_degraded_when_the_summary_resumes() -> None:
    parts = summarize.Parts()
    note = "話し手はアルバム『你好嗎我的朋友』を紹介しました。"
    for _ in range(2):
        doc = summarize.run(
            [summarize.Line(0, 4000, "今天介紹一張新的專輯")],
            note_chat(note, JA_WRITTEN),
            "ja",
            parts=parts,
            source=ZH.toward(JA),
        )
        assert doc.result.degraded
        parts = summarize.parse_parts(summarize.render_parts(parts))


def test_a_short_note_in_kanji_stays_with_the_notes_that_are_kept() -> None:
    quoting = "話し手はアルバム『你好嗎我的朋友』を紹介しました。"
    reply = {
        "topic": JA_WRITTEN,
        "points": [{"at": "00:00", "text": "新作発売"}, {"at": "00:02", "text": quoting}],
    }
    lines = [summarize.Line(0, 2000, "新的專輯"), summarize.Line(2000, 4000, "今天介紹")]

    def chat(messages: Sequence[Message], temperature: float) -> str:
        if messages[1]["content"].startswith("Part "):
            return json.dumps(reply)
        return note_chat(quoting, JA_WRITTEN)(messages, temperature)

    doc = summarize.run(lines, chat, "ja", source=ZH.toward(JA))
    assert doc.result.degraded and not doc.gaps


@pytest.mark.parametrize(("source", "sent_back"), [(ZH, False), (JAPANESE_SOURCE, True)])
def test_a_long_rejected_reply_is_not_sent_back_for_a_chinese_talk(
    source: Any, sent_back: bool
) -> None:
    runaway = '{"translations": [{"id": 1, "text": "' + "ララ" * 1000
    asked: list[list[Message]] = []

    def chat(messages: Sequence[Message], temperature: float) -> str:
        asked.append(list(messages))
        return runaway

    cues = [Cue(1, 0, 4000, "今天介紹一張新的專輯", lang=source.code)]
    translate.run(
        cues,
        chat,
        keep_english=True,
        lang=get("en"),
        max_retries=1,
        source=source,
    )
    assert any(message["content"] == runaway for message in asked[1]) is sent_back
