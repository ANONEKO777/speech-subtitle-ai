"""The clean-up of what the model leaves in a translation into the experimental wide targets: the
hesitation sounds it carries over from the speech, and the Thai polite particles.

Every sentence below is invented.
"""

from __future__ import annotations

import json

import pytest

from backend.core.languages import get as get_language
from backend.core.model import Cue
from backend.core.source_langs import (
    CHINESE_SOURCE,
    ENGLISH_SOURCE,
    JAPANESE_SOURCE,
    MIXED_SOURCE,
    SourceLanguage,
)
from backend.core.translate import Batch, GlossaryEntry, Unit, build_request, parse_reply

ZH_UH = "呃，今天的計畫已經準備好了，我們可以開始。"
ZH_CLEAR = "今天的計畫已經準備好了，我們可以開始。"
JA_UH = "えーと、今日の計画は準備ができました。"
JA_CLEAR = "今日の計画は準備ができました。"
TALKS = [
    pytest.param(CHINESE_SOURCE, "zh", ZH_UH, ZH_CLEAR, id="zh"),
    pytest.param(JAPANESE_SOURCE, "ja", JA_UH, JA_CLEAR, id="ja"),
    pytest.param(MIXED_SOURCE, "ja", JA_UH, JA_CLEAR, id="mixed"),
]


def read(
    source: SourceLanguage,
    spoken: str,
    code: str,
    said: str,
    reply: str,
    glossary: tuple[GlossaryEntry, ...] = (),
) -> str:
    lang = get_language(code)
    routed = source.toward(lang)
    cues = [Cue(1, 0, 6000, said, lang=spoken)]
    request = build_request(cues, Batch((Unit(0, 1),)), glossary, lang=lang, source=routed)
    body = json.dumps({"translations": [{"id": 1, lang.prompt.key: reply}]}, ensure_ascii=False)
    return parse_reply(body, request, cues, glossary, lang, routed.of(spoken))[1]


def zh(code: str, reply: str, said: str = ZH_UH) -> str:
    return read(CHINESE_SOURCE, "zh", code, said, reply)


SOUNDS = [
    ("ko", "음, 오늘 계획이 준비되었습니다.", "오늘 계획이 준비되었습니다."),
    ("ko", "아, 오늘 계획이 준비되었습니다.", "오늘 계획이 준비되었습니다."),
    ("es", "Eh, el plan de hoy está listo.", "El plan de hoy está listo."),
    ("es", "eh el plan de hoy está listo.", "el plan de hoy está listo."),
    ("fr", "Euh, le plan est prêt.", "Le plan est prêt."),
    ("fr", "Heu… c'est prêt pour aujourd'hui.", "C'est prêt pour aujourd'hui."),
    ("fr", "Eh, le plan est prêt.", "Le plan est prêt."),
    ("de", "Äh, der Plan ist fertig.", "Der Plan ist fertig."),
    ("de", "ähm der Plan ist fertig.", "der Plan ist fertig."),
    ("pt", "Hum, o plano está pronto.", "O plano está pronto."),
    ("pt", "Eh, o plano está pronto.", "O plano está pronto."),
    ("it", "Ehm, il piano è pronto.", "Il piano è pronto."),
    ("it", "Eh, il piano è pronto.", "Il piano è pronto."),
    ("ru", "Эм, план на сегодня готов.", "План на сегодня готов."),
    ("ru", "Эмм, план на сегодня готов.", "План на сегодня готов."),
    ("vi", "Ừm, kế hoạch hôm nay đã xong.", "Kế hoạch hôm nay đã xong."),
    ("vi", "À, kế hoạch hôm nay đã xong.", "Kế hoạch hôm nay đã xong."),
    ("th", "เอ่อ แผนของวันนี้พร้อมแล้ว", "แผนของวันนี้พร้อมแล้ว"),
    ("th", "อืม แผนของวันนี้พร้อมแล้ว", "แผนของวันนี้พร้อมแล้ว"),
    ("th", "อ๋อ แผนของวันนี้พร้อมแล้ว", "แผนของวันนี้พร้อมแล้ว"),
    ("id", "Eh, rencana hari ini sudah siap.", "Rencana hari ini sudah siap."),
]

WORDS = [
    ("ko", "음악 계획이 준비되었습니다."),
    ("ko", "음 하나하나를 준비했습니다."),
    ("ko", "어제 계획이 준비되었습니다."),
    ("ko", "그 계획은 오늘 준비되었습니다."),
    ("ko", "아이디어가 오늘 준비되었습니다."),
    ("es", "Este plan de hoy está listo."),
    ("es", "Este, el plan de hoy, está listo."),
    ("es", "Ehrlich está listo con el plan."),
    ("fr", "Eh bien, le plan est prêt."),
    ("fr", "Heureusement, le plan est prêt."),
    ("de", "Ähnlich ist der Plan von heute."),
    ("de", "Eh klar, der Plan ist fertig."),
    ("pt", "É o plano de hoje que está pronto."),
    ("pt", "É, o plano de hoje está pronto."),
    ("pt", "Humanos fizeram o plano de hoje."),
    ("it", "Eh già, il piano è pronto."),
    ("it", "È il piano di oggi che è pronto."),
    ("ru", "Эмоции сегодня готовы к работе."),
    ("ru", "Это план на сегодня."),
    ("vi", "À ra vậy, kế hoạch đã xong."),
    ("vi", "Ừ, kế hoạch hôm nay đã xong."),
    ("th", "อืมมมแผนของวันนี้พร้อมแล้ว"),
    ("id", "Ehsan sudah siap dengan rencana."),
]


class TestHesitations:
    @pytest.mark.parametrize(("source", "spoken", "uh", "clear"), TALKS)
    @pytest.mark.parametrize(("code", "reply", "wanted"), SOUNDS)
    def test_a_sound_the_speaker_made_is_taken_out_of_the_start_of_the_cue(
        self,
        source: SourceLanguage,
        spoken: str,
        uh: str,
        clear: str,
        code: str,
        reply: str,
        wanted: str,
    ) -> None:
        assert read(source, spoken, code, uh, reply) == wanted
        assert read(source, spoken, code, clear, reply) == reply

    @pytest.mark.parametrize(("code", "reply"), WORDS)
    def test_a_word_that_starts_like_a_sound_stays(self, code: str, reply: str) -> None:
        assert zh(code, reply) == reply

    @pytest.mark.parametrize(
        "said", ["嗯，計畫已經準備好了。", "那呃，計畫已經準備好了。", "呃呃計畫已經準備好了。"]
    )
    def test_the_ways_a_chinese_cue_hesitates(self, said: str) -> None:
        assert zh("de", "Äh, der Plan ist fertig.", said) == "Der Plan ist fertig."

    @pytest.mark.parametrize(
        ("said", "hesitates"),
        [
            ("えっと計画の準備ができました。", True),
            ("えー計画の準備ができました。", True),
            ("うーん、計画の準備ができました。", True),
            ("あのー計画の準備ができました。", True),
            ("あの、計画の準備ができました。", True),
            ("あの計画の準備ができました。", False),
            ("ええ、計画の準備ができました。", False),
            ("ええとても良い計画ができました。", False),
            ("あ、計画の準備ができました。", False),
        ],
    )
    def test_the_ways_a_japanese_cue_hesitates(self, said: str, hesitates: bool) -> None:
        reply = "Äh, der Plan ist fertig."
        wanted = "Der Plan ist fertig." if hesitates else reply
        assert read(JAPANESE_SOURCE, "ja", "de", said, reply) == wanted

    @pytest.mark.parametrize(
        ("code", "reply"), [("fr", "Euh..."), ("ko", "음,"), ("de", "Äh, äh."), ("th", "เอ่อ")]
    )
    def test_a_cue_that_is_only_a_sound_keeps_it(self, code: str, reply: str) -> None:
        assert zh(code, reply, "呃。") == reply

    @pytest.mark.parametrize(
        ("code", "reply"),
        [
            ("fr", "Euh ? Qu'avez-vous dit ?"),
            ("fr", "Euh… ? Qu'avez-vous dit ?"),
            ("fr", "Eh… ! Le plan est prêt."),
            ("de", "Äh : der Plan ist fertig."),
            ("de", "Äh -"),
        ],
    )
    def test_a_mark_that_needs_the_sound_never_opens_the_cue(self, code: str, reply: str) -> None:
        assert zh(code, reply, "嗯？你說什麼？") == reply

    def test_a_dash_after_a_sound_goes_with_it_and_a_minus_sign_stays(self) -> None:
        assert zh("de", "Äh - der Plan ist fertig.") == "Der Plan ist fertig."
        assert zh("it", "Eh - il piano è pronto.") == "Il piano è pronto."
        assert zh("de", "Äh -5 Grad sind es heute.") == "-5 Grad sind es heute."

    def test_a_sound_said_twice_goes_whole(self) -> None:
        assert zh("id", "Eh, eh, rencananya sudah siap.") == "Rencananya sudah siap."

    def test_the_capital_goes_to_the_next_word_only_when_it_has_none_of_its_own(self) -> None:
        assert zh("es", "Eh, ¿empezamos con el plan?") == "¿Empezamos con el plan?"
        assert zh("fr", "Euh, iPhone est prêt.") == "iPhone est prêt."
        assert zh("fr", "Euh, 3 plans sont prêts.") == "3 plans sont prêts."
        assert zh("de", "Äh .NET ist fertig für heute.") == ".NET ist fertig für heute."

    def test_a_translation_from_a_term_list_is_kept_as_it_is(self) -> None:
        listed = (GlossaryEntry("計畫", "plan", listed=True),)
        cleaned = read(
            CHINESE_SOURCE, "zh", "fr", ZH_UH, "Euh, plans prêts pour nous tous.", listed
        )
        assert cleaned == "plans prêts pour nous tous."

    def test_each_cue_of_a_sentence_is_judged_by_its_own_words(self) -> None:
        lang = get_language("de")
        source = CHINESE_SOURCE.toward(lang)
        cues = [
            Cue(1, 0, 3000, "今天的計畫已經準備好了，", lang="zh"),
            Cue(2, 3000, 6000, "呃，我們可以開始。", lang="zh"),
        ]
        request = build_request(cues, Batch((Unit(0, 2),)), (), lang=lang, source=source)
        reply = "[[1]]Äh, der Plan ist fertig, [[2]]äh, wir können anfangen."
        body = json.dumps({"translations": [{"id": 1, "text": reply}]}, ensure_ascii=False)
        assert parse_reply(body, request, cues, (), lang, source) == {
            1: "Äh, der Plan ist fertig,",
            2: "wir können anfangen.",
        }

    @pytest.mark.parametrize("code", ["fr", "de", "ko", "th"])
    def test_an_english_talk_and_the_english_of_a_mixed_talk_are_left_alone(
        self, code: str
    ) -> None:
        reply = next(reply for row, reply, _ in SOUNDS if row == code)
        said = "Er, the plan for today is ready."
        for source in (ENGLISH_SOURCE, MIXED_SOURCE):
            assert read(source, "en", code, said, reply) == reply


class TestThaiParticles:
    @pytest.mark.parametrize(("source", "spoken", "uh", "clear"), TALKS)
    @pytest.mark.parametrize(
        ("reply", "wanted"),
        [
            ("แผนของวันนี้พร้อมแล้วครับ", "แผนของวันนี้พร้อมแล้ว"),
            ("แผนของวันนี้พร้อมแล้วค่ะ", "แผนของวันนี้พร้อมแล้ว"),
            ("แผนของวันนี้พร้อมแล้ว ค่ะ", "แผนของวันนี้พร้อมแล้ว"),
            ("แผนของวันนี้พร้อมไหมครับ?", "แผนของวันนี้พร้อมไหม?"),
        ],
    )
    def test_a_particle_at_the_end_of_a_cue_is_taken_out(
        self,
        source: SourceLanguage,
        spoken: str,
        uh: str,
        clear: str,
        reply: str,
        wanted: str,
    ) -> None:
        assert read(source, spoken, "th", clear, reply) == wanted

    @pytest.mark.parametrize(
        "reply",
        [
            "ทีมของเราเป็นผู้ชนะครับ",
            "กรุณาตรวจสอบแผนด้วยนะครับ",
            "กรุณาตรวจสอบแผนด้วยนะค่ะ",
            "กรุณาตรวจสอบแผนด้วยนะ  ครับ",
            "นี่คือหน้าสถานะ ครับ",
            "ทีมของเราตอบว่าครับ",
            "ทีมของเราตอบว่า ครับ",
            "ทีมของเราได้คะแนน",
            "วันนี้เราจะมาพูดถึงโยคะ",
            "โยคะ",
            "คำสอนบอกให้ละราคะ",
            "ผู้พูดคนต่อไปคือคุณฮารุคะ",
            "แผนของวันนี้พร้อมไหมคะ?",
            "พร้อมแล้วครับ เราเริ่มกันเลย",
        ],
    )
    def test_a_particle_that_may_be_part_of_the_sentence_stays(self, reply: str) -> None:
        assert zh("th", reply, ZH_CLEAR) == reply

    def test_a_cue_that_is_only_a_particle_keeps_it(self) -> None:
        assert zh("th", "ครับ", "對。") == "ครับ"
        assert zh("th", "เอ่อ ครับ", "呃，對。") == "ครับ"

    def test_an_english_talk_keeps_the_particle(self) -> None:
        said = "The plan for today is ready."
        for source in (ENGLISH_SOURCE, MIXED_SOURCE):
            assert read(source, "en", "th", said, "แผนพร้อมแล้วครับ") == "แผนพร้อมแล้วครับ"
