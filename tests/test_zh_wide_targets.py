"""A Mandarin talk translated into the ten languages after Japanese: their rows, prompts and checks,
and the screens their subtitles are cut into.

Every sentence below is invented.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from backend.core import translate
from backend.core.languages import LANGUAGES, Language
from backend.core.languages import get as get_language
from backend.core.model import Cue
from backend.core.pipeline import Settings
from backend.core.source_langs import (
    CHINESE_SOURCE,
    ENGLISH_SOURCE,
    JAPANESE_SOURCE,
    SourceLanguage,
)
from backend.core.target_routes import OnFailure, Screen
from backend.core.translate import Batch, Failure, Unit, build_request, parse_reply
from backend.llm.ask import ReplyError
from backend.llm.client import Message

TEN = ("ko", "es", "fr", "de", "pt", "it", "ru", "vi", "th", "id")
TALK = "上個月我用虛幻引擎做了一個新的關卡，然後分享給團隊。"
GOOD = {
    "ko": "지난달에 저는 Unreal Engine으로 새 레벨을 만들어 팀에 공유했습니다.",
    "es": "El mes pasado hice un nivel nuevo con Unreal Engine y lo compartí con el equipo.",
    "fr": "Le mois dernier, j'ai créé un nouveau niveau avec Unreal Engine et je l'ai partagé.",
    "de": "Letzten Monat habe ich mit Unreal Engine ein neues Level gebaut und es geteilt.",
    "pt": "No mês passado, eu fiz uma fase nova no Unreal Engine e compartilhei com a equipe.",
    "it": "Il mese scorso ho creato un nuovo livello con Unreal Engine e l'ho condiviso.",
    "ru": "В прошлом месяце я сделал новый уровень в Unreal Engine и показал его команде.",
    "vi": "Tháng trước, tôi đã làm một màn chơi mới bằng Unreal Engine và chia sẻ với nhóm.",
    "th": "เดือนที่แล้ว ฉันสร้างด่านใหม่ด้วย Unreal Engine แล้วแชร์ให้ทีม",
    "id": "Bulan lalu, saya membuat level baru dengan Unreal Engine dan membagikannya ke tim.",
}


def _routed(code: str) -> tuple[Language, SourceLanguage]:
    lang = get_language(code)
    return lang, CHINESE_SOURCE.toward(lang)


def system_prompt(code: str, text: str = TALK) -> str:
    lang, source = _routed(code)
    cues = [Cue(1, 0, 6000, text, lang="zh")]
    request = build_request(cues, Batch((Unit(0, 1),)), (), lang=lang, source=source)
    return request.messages[0]["content"]


def read(code: str, reply: str, text: str = TALK) -> str:
    lang, source = _routed(code)
    cues = [Cue(1, 0, 6000, text, lang="zh")]
    request = build_request(cues, Batch((Unit(0, 1),)), (), lang=lang, source=source)
    body = json.dumps({"translations": [{"id": 1, "text": reply}]}, ensure_ascii=False)
    return parse_reply(body, request, cues, (), lang, source)[1]


def refused(code: str, reply: str, text: str = TALK) -> str:
    with pytest.raises(ReplyError) as caught:
        read(code, reply, text)
    return str(caught.value)


class TestRows:
    def test_a_chinese_talk_reaches_english_japanese_and_the_ten(self) -> None:
        assert [lang.code for lang in CHINESE_SOURCE.supported_targets()] == [
            "en",
            "ja",
            "ko",
            "es",
            "fr",
            "de",
            "pt",
            "it",
            "ru",
            "vi",
            "th",
            "id",
        ]
        with pytest.raises(ValueError, match="into en, ja, ko, es"):
            Settings("e", "a", "v", "l", source_lang="zh", target_lang="zh-TW")

    @pytest.mark.parametrize("code", TEN)
    def test_each_is_experimental(self, code: str) -> None:
        assert CHINESE_SOURCE.experimental(get_language(code))

    def test_a_failed_korean_cue_falls_back_to_english_and_the_others_are_left_empty(
        self,
    ) -> None:
        policies = {code: _routed(code)[1].on_failure for code in TEN}
        assert policies.pop("ko") is OnFailure.ENGLISH_PIVOT
        assert set(policies.values()) == {OnFailure.LEAVE_EMPTY}

    def test_the_ten_cut_their_subtitles_into_screens_and_english_and_japanese_do_not(
        self,
    ) -> None:
        cut = {c for c, lang in LANGUAGES.items() if CHINESE_SOURCE.toward(lang).screen}
        assert cut == set(TEN)
        assert CHINESE_SOURCE.toward(get_language("th")).screen == Screen(
            42, ("Leelawadee UI", "Tahoma")
        )

    def test_the_rows_of_the_other_talks_did_not_gain_a_screen(self) -> None:
        assert not any(ENGLISH_SOURCE.toward(lang).screen for lang in LANGUAGES.values())
        assert JAPANESE_SOURCE.toward(get_language("ko")).screen is None

    @pytest.mark.parametrize(
        ("code", "wanted"),
        [
            ("ko", "polite 합니다 endings only"),
            ("es", "as usted or ustedes, never as tú or vosotros"),
            ("fr", "as vous throughout, never as tu"),
            ("de", "as Sie throughout, never as du or ihr"),
            ("pt", "Write natural spoken Brazilian Portuguese"),
            ("it", "as voi throughout, never as tu or Lei"),
            ("ru", "as вы throughout, never as ты"),
            ("vi", "as bạn or các bạn throughout"),
            ("th", "a courtesy phrase that the Chinese does not say"),
            ("id", "as Anda throughout, never as kamu"),
        ],
    )
    def test_the_prompt_states_the_rule_of_the_language(self, code: str, wanted: str) -> None:
        system = system_prompt(code)
        assert wanted in system
        assert f"into {get_language(code).prompt.target}." in system
        assert "Never leave a Chinese character in the translation" in system
        for foreign in ("Taiwan", "Perforce", "kanji", "katakana"):
            assert foreign not in system, foreign

    @pytest.mark.parametrize("code", TEN)
    def test_a_name_chinese_spells_its_own_way_is_given_to_the_model(self, code: str) -> None:
        assert '"虛幻引擎 (虚幻引擎)" must be translated as "Unreal Engine"' in system_prompt(code)

    @pytest.mark.parametrize("code", TEN)
    def test_the_worked_example_passes_the_checks_it_asks_for(self, code: str) -> None:
        lang, source = _routed(code)
        cues = [
            Cue(7, 0, 2000, "上個月，我做了一件有點", lang="zh"),
            Cue(8, 2000, 4000, "離譜的事。", lang="zh"),
            Cue(9, 4000, 6000, "我送出了 2,000 個 PR。", lang="zh"),
        ]
        request = build_request(cues, Batch((Unit(0, 2), Unit(2, 3))), (), lang=lang, source=source)
        assert source.example(lang) in request.messages[0]["content"]
        assert set(parse_reply(source.example(lang), request, cues, (), lang, source)) == {7, 8, 9}

    @pytest.mark.parametrize("code", TEN)
    def test_the_notes_prompt_asks_for_the_language(self, code: str) -> None:
        _, source = _routed(code)
        notes = (Path("backend/core/prompts") / source.summary_map).read_text(encoding="utf-8")
        for mark, text in source.summary_marks.items():
            notes = notes.replace(mark, text)
        name = get_language(code).name
        assert "Mandarin" in notes and "<<" not in notes
        assert f"Write every field in {name}, never in Chinese." in notes


class TestChecks:
    @pytest.mark.parametrize("code", TEN)
    def test_a_good_reply_passes(self, code: str) -> None:
        assert read(code, GOOD[code]) == GOOD[code]

    @pytest.mark.parametrize("code", TEN)
    def test_a_reply_that_copies_the_chinese_is_refused(self, code: str) -> None:
        assert "Chinese" in refused(code, TALK)
        assert "Chinese" in refused(code, f"{GOOD[code]} 關卡")

    @pytest.mark.parametrize("code", ["es", "fr", "de", "pt", "it", "id", "vi"])
    def test_a_reply_in_english_is_refused(self, code: str) -> None:
        assert "English" in refused(code, "Last month I made a new level and shared it with you")

    @pytest.mark.parametrize(
        ("code", "wrong", "named"),
        [
            ("es", "Isso não é uma boa ideia", "Portuguese"),
            ("it", "Les équipes sont très contentes", "French"),
            ("id", "Das ist nicht gut", "German"),
        ],
    )
    def test_a_reply_in_another_latin_language_is_refused(
        self, code: str, wrong: str, named: str
    ) -> None:
        assert f"written in {named}" in refused(code, wrong)

    def test_vietnamese_without_its_diacritics_is_refused(self) -> None:
        assert "diacritics" in refused("vi", "Thang truoc toi da lam mot man choi moi")

    def test_a_latin_letter_inside_a_russian_or_korean_word_is_refused(self) -> None:
        assert "inside a Russian word" in refused("ru", "Мы сделали релизa в прошлом месяце")
        assert "inside a Hangul word" in refused("ko", "지난달에 저는 새 레벨level을 만들었습니다")

    @pytest.mark.parametrize("code", ["ko", "ru", "th"])
    def test_a_sentence_in_its_own_script_must_come_back_in_that_script(self, code: str) -> None:
        assert "is not translated into" in refused(code, "Unreal Engine")
        assert "English text" in refused(code, f"{GOOD[code]} and then we shared the rest")

    @pytest.mark.parametrize("code", TEN)
    def test_a_runaway_reply_is_refused_and_a_dense_one_is_not(self, code: str) -> None:
        _, source = _routed(code)
        assert source.density is not None
        limit = int(source.density.max_per_en_char * len(TALK) + source.density.slack)
        word = {"ko": "단어 ", "ru": "слово ", "th": "คำ ", "vi": "những "}.get(code, "palabra ")
        long = (word * (limit // len(word) + 2)).strip()
        assert "far longer" in refused(code, long)
        assert read(code, long[:limit].strip())

    def test_the_length_limit_of_each_is_the_one_measured_for_it(self) -> None:
        limits = {}
        for code in TEN:
            density = _routed(code)[1].density
            assert density is not None
            limits[code] = density.max_per_en_char
        assert limits == {
            "ko": 2.8,
            "es": 6.0,
            "fr": 6.3,
            "de": 6.4,
            "pt": 5.7,
            "it": 6.0,
            "ru": 5.3,
            "vi": 5.5,
            "th": 4.6,
            "id": 6.0,
        }

    def test_a_cue_that_fails_every_attempt_is_left_empty_and_counted(self) -> None:
        def chat(messages: Sequence[Message], temperature: float) -> str:
            return json.dumps({"translations": [{"id": 1, "text": TALK}]}, ensure_ascii=False)

        failures: list[Failure] = []
        cues = translate.run(
            [Cue(1, 0, 3000, TALK, lang="zh")],
            chat,
            keep_english=True,
            sleep=lambda _s: None,
            lang=get_language("es"),
            source=CHINESE_SOURCE,
            on_failure=failures.append,
        )
        assert cues[0].zh == "" and failures == [Failure(1, english=False)]

    def test_a_korean_cue_that_fails_every_attempt_shows_its_english(self) -> None:
        def chat(messages: Sequence[Message], temperature: float) -> str:
            english = "into English" in messages[0]["content"]
            text = "Last month I made a new level." if english else TALK
            return json.dumps({"translations": [{"id": 1, "text": text}]}, ensure_ascii=False)

        failures: list[Failure] = []
        cues = translate.run(
            [Cue(1, 0, 3000, TALK, lang="zh")],
            chat,
            keep_english=True,
            sleep=lambda _s: None,
            lang=get_language("ko"),
            source=CHINESE_SOURCE,
            on_failure=failures.append,
        )
        assert cues[0].zh == "Last month I made a new level."
        assert failures == [Failure(1, english=True)]


class TestCleanAndNotes:
    def test_chinese_marks_become_the_marks_of_the_language(self) -> None:
        _, spanish = _routed("es")
        assert (
            spanish.clean("Primero（el plan），luego《Viaje》？")
            == 'Primero (el plan), luego"Viaje"?'
        )

    def test_the_space_french_puts_before_a_mark_stays(self) -> None:
        _, french = _routed("fr")
        assert french.clean("Vous êtes prêts ?") == "Vous êtes prêts ?"

    @pytest.mark.parametrize("code", TEN)
    def test_a_note_left_in_chinese_is_refused_and_one_that_quotes_a_title_is_kept(
        self, code: str
    ) -> None:
        _, source = _routed(code)
        assert source.problem("講者介紹了一個新的系統架構") is not None
        assert source.kept_note is not None
        assert source.kept_note("講者介紹了一個新的系統架構") is not None
        quoted = f"{GOOD[code]} 《黑神話悟空傳說故事》"
        assert source.problem(quoted) is not None and source.kept_note(quoted) is None
