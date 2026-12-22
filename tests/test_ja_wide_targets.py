# pyright: reportPrivateUsage=false
"""A Japanese talk translated into the nine languages after Korean (J9): their rows, prompts and
checks, and the cutting of their subtitles into screens of two lines.

Every sentence below is invented.
"""

from __future__ import annotations

import json
import random
import re
import time
import unicodedata
from collections.abc import Callable, Sequence
from itertools import accumulate, pairwise
from pathlib import Path
from typing import Any

import pytest
from test_api import GUARD, open_client
from test_ja_targets import derive_keys, target_fakes
from test_japanese import ja_settings, whisper_words
from test_pipeline import Fakes
from test_queue import QueueRig
from test_summarize import good_map, good_reduce

from backend.core import fonts, line_breaks, pipeline, render, translate
from backend.core.ja_routes import ROUTES
from backend.core.languages import LANGUAGES, Wrap
from backend.core.languages import get as get_language
from backend.core.line_breaks import ASS_ZH_LINE_COLUMNS, MIN_SCREEN_MS, to_screens, wrap_line
from backend.core.model import Cue, Segment
from backend.core.notices import notices_of
from backend.core.pipeline import Settings, run, save_edited_cues
from backend.core.playback import Playback, write_playback
from backend.core.render import BurnBook, BurnJob, SubtitleLook, _ass_file
from backend.core.segmenter import merge_words
from backend.core.source_langs import ENGLISH_SOURCE, JAPANESE_SOURCE, MIXED_SOURCE
from backend.core.subtitle_io import (
    parse_srt,
    parse_subs,
    parse_vtt,
    read_text_file,
    render_api_subs,
    render_ass,
    render_burn_ass,
    render_srt,
)
from backend.core.target_routes import OnFailure, Screen
from backend.core.thai_words import word_ends
from backend.core.translate import Batch, Failure, Unit, build_request, parse_reply
from backend.llm.ask import ReplyError
from backend.llm.client import Message
from backend.main import AppConfig, create_app

NINE = ("es", "fr", "de", "pt", "it", "ru", "vi", "th", "id")
ENTRIES = (
    "先月、ちょっととんでもないことをやりました。",
    "二千件のPRを出しました。",
)
TALK = (
    "ええと、先月、パワフォースのブランチを切って、東洋テクニカのワークフローをシェルブしました。"
)
GOOD = {
    "es": "El mes pasado creé una rama en Perforce y dejé los cambios en un shelve.",
    "fr": "Le mois dernier, j'ai créé une branche dans Perforce pour y garder mes changements.",
    "de": "Letzten Monat habe ich einen Branch in Perforce angelegt und die Änderungen geparkt.",
    "pt": "No mês passado, criei um branch no Perforce e guardei as mudanças num shelve.",
    "it": "Il mese scorso ho creato un branch in Perforce e ho messo da parte le modifiche.",
    "ru": "В прошлом месяце я создал ветку в Perforce и отложил изменения в shelve.",
    "vi": "Tháng trước, tôi đã tạo một nhánh trong Perforce và tạm cất các thay đổi.",
    "th": "เดือนที่แล้ว ฉันสร้าง branch ใน Perforce และเก็บการเปลี่ยนแปลงไว้ใน shelve",
    "id": "Bulan lalu, saya membuat branch di Perforce dan menyimpan perubahan itu di shelve.",
}


def request_for(code: str, text: str = TALK) -> tuple[list[Cue], translate.BatchRequest]:
    source = JAPANESE_SOURCE.toward(get_language(code))
    cues = [Cue(1, 0, 6000, text, lang="ja")]
    glossary = translate.default_glossary("ja")
    request = build_request(
        cues, Batch((Unit(0, 1),)), glossary, lang=get_language(code), source=source
    )
    return cues, request


def read(code: str, reply: str, text: str = ENTRIES[0]) -> str:
    lang, source = get_language(code), JAPANESE_SOURCE.toward(get_language(code))
    cues = [Cue(1, 0, 6000, text, lang="ja")]
    request = build_request(cues, Batch((Unit(0, 1),)), (), lang=lang, source=source)
    body = json.dumps({"translations": [{"id": 1, "text": reply}]}, ensure_ascii=False)
    return parse_reply(body, request, cues, (), lang, source)[1]


def refused(code: str, reply: str, text: str = ENTRIES[0]) -> str:
    with pytest.raises(ReplyError) as caught:
        read(code, reply, text)
    return str(caught.value)


class TestRows:
    def test_the_nine_are_targets_of_a_japanese_talk_and_all_experimental(self) -> None:
        for code in NINE:
            lang = get_language(code)
            assert JAPANESE_SOURCE.supports(lang) and JAPANESE_SOURCE.experimental(lang), code
            assert MIXED_SOURCE.supports(lang) and MIXED_SOURCE.experimental(lang), code
            assert ROUTES[code].on_failure is OnFailure.LEAVE_EMPTY, code

    def test_only_the_nine_cut_their_subtitles_into_screens(self) -> None:
        cut = {c for c, lang in LANGUAGES.items() if JAPANESE_SOURCE.toward(lang).screen}
        assert cut == set(NINE)
        assert not any(ENGLISH_SOURCE.toward(lang).screen for lang in LANGUAGES.values())
        assert {c for c, lang in LANGUAGES.items() if MIXED_SOURCE.toward(lang).screen} == set(NINE)

    def test_the_length_limit_of_each_is_the_one_p25_proposed(self) -> None:
        limits = {code: ROUTES[code].density.max_per_en_char for code in NINE}
        assert limits == {
            "es": 5.0,
            "fr": 5.8,
            "de": 5.1,
            "pt": 5.0,
            "it": 4.9,
            "ru": 4.7,
            "vi": 4.5,
            "th": 4.2,
            "id": 5.3,
        }
        assert {ROUTES[code].density.slack for code in NINE} == {8}

    @pytest.mark.parametrize(
        ("code", "wanted"),
        [
            ("es", "as usted or ustedes, never as tú or vosotros"),
            ("fr", "as vous throughout, never as tu"),
            ("de", "as Sie throughout, never as du or ihr"),
            ("pt", "as você or vocês throughout, never as tu or vós"),
            ("it", "as voi throughout, never as tu or Lei"),
            ("ru", "Put the subject of a sentence in the nominative"),
            ("ru", "as вы throughout, never as ты"),
            ("vi", "as bạn or các bạn throughout"),
            ("th", "no polite particles such as ครับ, ค่ะ or คะ"),
            ("th", "Never add an apology"),
            ("id", "as Anda throughout, never as kamu"),
        ],
    )
    def test_the_prompt_states_the_rule_of_the_language(self, code: str, wanted: str) -> None:
        system = request_for(code)[1].messages[0]["content"]
        assert wanted in system
        assert f"into {get_language(code).prompt.target}." in system
        assert "Taiwan" not in system and "Traditional" not in system

    @pytest.mark.parametrize("code", NINE)
    def test_the_terms_of_the_talk_are_told_in_the_fixed_form_of_the_language(
        self, code: str
    ) -> None:
        branch = {"es": "rama", "fr": "branche", "de": "Branch", "ru": "ветка", "vi": "nhánh"}
        workflow = {
            "es": "flujo de trabajo",
            "fr": "workflow",
            "de": "Workflow",
            "pt": "fluxo de trabalho",
            "it": "flusso di lavoro",
            "ru": "рабочий процесс",
            "vi": "quy trình làm việc",
            "th": "เวิร์กโฟลว์",
            "id": "alur kerja",
        }
        system = request_for(code)[1].messages[0]["content"]
        for said, written in (
            ("ブランチ", branch.get(code, "branch")),
            ("ワークフロー", workflow[code]),
            ("シェルブ", "shelve"),
            ("東洋テクニカ", "Toyo Corporation"),
        ):
            assert f'"{said}" must be translated as "{written}"' in system, said

    @pytest.mark.parametrize("code", NINE)
    def test_the_worked_example_passes_the_checks_it_asks_for(self, code: str) -> None:
        lang, source = get_language(code), JAPANESE_SOURCE.toward(get_language(code))
        cues = [
            Cue(7, 0, 2000, "先月、ちょっと", lang="ja"),
            Cue(8, 2000, 4000, "とんでもないことをやりました。", lang="ja"),
            Cue(9, 4000, 6000, ENTRIES[1], lang="ja"),
        ]
        request = build_request(cues, Batch((Unit(0, 2), Unit(2, 3))), (), lang=lang, source=source)
        assert source.example(lang) in request.messages[0]["content"]
        assert set(parse_reply(source.example(lang), request, cues, (), lang, source)) == {7, 8, 9}


class TestChecks:
    @pytest.mark.parametrize("code", NINE)
    def test_a_good_reply_passes(self, code: str) -> None:
        assert read(code, GOOD[code], TALK) == GOOD[code]

    @pytest.mark.parametrize("code", NINE)
    def test_japanese_left_in_a_reply_is_refused(self, code: str) -> None:
        for left in ("ブランチ", "分支", "ｳ"):
            assert re.search("kana|Chinese", refused(code, f"{GOOD[code]} {left}", TALK)), left

    @pytest.mark.parametrize("code", ["es", "fr", "de", "pt", "it", "id", "vi"])
    def test_a_reply_in_english_is_refused(self, code: str) -> None:
        assert "English" in refused(code, "Then we can see what is new there")

    @pytest.mark.parametrize(
        ("code", "wrong", "named"),
        [
            ("es", "Isso não é uma boa ideia", "Portuguese"),
            ("fr", "Los cambios están muy bien", "Spanish"),
            ("it", "Les équipes sont très contentes", "French"),
            ("de", "Perubahan ini sudah siap", "Indonesian"),
            ("id", "Das ist nicht gut", "German"),
        ],
    )
    def test_a_reply_in_another_latin_language_is_refused(
        self, code: str, wrong: str, named: str
    ) -> None:
        assert f"written in {named}" in refused(code, wrong)

    def test_a_name_with_a_foreign_word_in_it_is_not_another_language(self) -> None:
        assert read("es", "Usamos The Foundry cada día.")
        assert read("de", "Wir nutzen Claude Code und Visual Studio Code.")

    def test_vietnamese_without_its_diacritics_is_refused(self) -> None:
        assert "diacritics" in refused("vi", "Thang truoc toi da lam mot viec la")
        assert read("vi", "Claude Code, GitHub Copilot, Visual Studio Code, Docker, Slack")

    def test_a_latin_letter_inside_a_russian_word_is_refused(self) -> None:
        assert "inside a Russian word" in refused("ru", "Мы сделали релизa в прошлом месяце")
        assert read("ru", "Это pull request-ы и API в Perforce")

    @pytest.mark.parametrize("code", ["ru", "th"])
    def test_an_english_sentence_inside_another_script_is_refused(self, code: str) -> None:
        tail = f"{GOOD[code]} and then we will see the rest"
        assert "English text" in refused(code, tail, TALK)

    @pytest.mark.parametrize("code", ["ru", "th"])
    def test_a_reply_with_no_letter_of_its_script_is_refused(self, code: str) -> None:
        assert "is not translated into" in refused(code, "Perforce")

    @pytest.mark.parametrize("code", NINE)
    def test_a_runaway_reply_is_refused_and_a_dense_one_is_not(self, code: str) -> None:
        limit = int(ROUTES[code].density.max_per_en_char * len(TALK) + 8)
        word = {"ru": "слово ", "th": "คำ ", "vi": "những "}.get(code, "palabra ")
        long = (word * (limit // len(word) + 2)).strip()
        assert "far longer" in refused(code, long, TALK)
        assert read(code, long[:limit].strip(), TALK)

    def test_a_cue_that_fails_every_attempt_is_left_empty_and_counted(self) -> None:
        def chat(messages: Sequence[Message], temperature: float) -> str:
            return json.dumps({"translations": [{"id": 1, "text": "ブランチ"}]}, ensure_ascii=False)

        failures: list[Failure] = []
        cues = translate.run(
            [Cue(1, 0, 3000, TALK, lang="ja")],
            chat,
            keep_english=True,
            sleep=lambda _s: None,
            lang=get_language("fr"),
            source=JAPANESE_SOURCE,
            on_failure=failures.append,
        )
        assert cues[0].zh == "" and failures == [Failure(1, english=False)]


FR = Screen(42)


def no_dictionary(_text: str) -> None:
    """`word_ends` on a computer with no Thai dictionary."""


THAI_RUN = (
    "วันนี้อากาศดีมากเราจึงออกไปเดินเล่นในสวนสาธารณะใกล้บ้านแล้วแวะซื้อผลไม้จากร้านเล็กๆริมถนนก่อนกลับมาทำอาหารเย็น"
)
LONG = (
    "Le mois dernier, nous avons refait toute la chaîne de livraison de notre jeu. "
    "Les artistes envoient leurs fichiers, le serveur les vérifie, puis il prévient l'équipe "
    "par message quand une version est prête."
)


def shown(text: str, ms: int = 12000, wrap: Wrap = Wrap.SPACES, columns: int = 42) -> list[Cue]:
    return to_screens([Cue(5, 1000, 1000 + ms, "原文", text, "ja")], wrap, Screen(columns))


def width(line: str) -> int:
    return sum(
        0
        if unicodedata.category(c) in ("Mn", "Me", "Cf")
        else 2
        if unicodedata.east_asian_width(c) in "WF"
        else 1
        for c in line
    )


class TestScreens:
    def test_without_a_screen_the_cues_are_as_they_are(self) -> None:
        cues = [Cue(7, 0, 9000, "a", LONG, "ja")]
        assert to_screens(cues, Wrap.SPACES, None) == cues

    def test_a_cue_that_fits_two_lines_is_one_screen_with_its_time(self) -> None:
        (cue,) = shown("Les artistes envoient leurs fichiers, puis le serveur les vérifie.")
        assert (cue.start_ms, cue.end_ms, cue.src) == (1000, 13000, "原文")
        assert cue.zh == "Les artistes envoient leurs\nfichiers, puis le serveur les vérifie."

    def test_a_long_cue_becomes_screens_of_two_lines_that_share_its_time(self) -> None:
        screens = shown(LONG)
        assert len(screens) == 3
        assert [c.id for c in screens] == [1, 2, 3]
        for cue in screens:
            lines = cue.zh.split("\n")
            assert len(lines) <= 2 and all(width(line) <= 42 for line in lines), cue.zh
            assert cue.src == "原文"
        assert " ".join(c.zh.replace("\n", " ") for c in screens) == LONG
        assert screens[0].start_ms == 1000 and screens[-1].end_ms == 13000
        assert all(a.end_ms == b.start_ms for a, b in pairwise(screens))

    def test_a_screen_stays_up_in_proportion_to_its_text(self) -> None:
        screens = shown(LONG)
        total = sum(width(c.zh.replace("\n", " ")) for c in screens)
        for cue in screens:
            share = width(cue.zh.replace("\n", " ")) / total
            assert abs((cue.end_ms - cue.start_ms) - 12000 * share) < 400

    def test_a_screen_ends_with_its_sentence_when_one_is_near_the_middle(self) -> None:
        first, second = shown(
            "Nous avons changé le serveur de fichiers au printemps. "
            "Depuis, les équipes attendent beaucoup moins longtemps."
        )
        assert first.zh.endswith("printemps.") and second.zh.startswith("Depuis")

    def test_a_cue_too_short_in_time_keeps_all_its_lines(self) -> None:
        (cue,) = shown(LONG, ms=1500)
        assert len(cue.zh.split("\n")) > 2 and (cue.start_ms, cue.end_ms) == (1000, 2500)

    @pytest.mark.parametrize("ms", [2200, 3900])
    def test_a_cue_too_short_for_two_lines_a_screen_is_still_cut(self, ms: int) -> None:
        text = " ".join([LONG, "Personne ne doit rester tard le soir pour attendre la fin."])
        (whole,) = shown(text, ms=1500)
        lines = len(whole.zh.split("\n"))
        screens = shown(text, ms=ms)
        assert len(screens) == ms // MIN_SCREEN_MS
        most = -(-lines // len(screens))
        assert most > 2
        for cue in screens:
            assert len(cue.zh.split("\n")) <= most, cue.zh
            assert all(width(line) <= 42 for line in cue.zh.split("\n"))
            assert cue.end_ms - cue.start_ms >= MIN_SCREEN_MS
        assert " ".join(c.zh for c in screens).split() == text.split()

    @pytest.mark.parametrize("letters", [37, 110])
    @pytest.mark.parametrize("ms", [1500, 12000])
    def test_a_word_wider_than_a_line_takes_a_line_and_the_rest_is_cut(
        self, letters: int, ms: int
    ) -> None:
        word = "https://example.org/" + "a" * letters
        text = f"Ouvrez {word} puis {LONG}"
        screens = shown(text, ms=ms)
        lines = [line for cue in screens for line in cue.zh.split("\n")]
        assert word in lines
        assert all(width(line) <= 42 for line in lines if line != word)
        assert " ".join(lines).split() == text.split()
        if ms == 12000:
            assert all(len(cue.zh.split("\n")) <= 2 for cue in screens)
        else:
            assert len(screens) == 1

    @pytest.mark.parametrize("wrap", [Wrap.SPACES, Wrap.THAI])
    def test_the_window_gets_the_screens_of_the_files_when_time_is_short(self, wrap: Wrap) -> None:
        text = " ".join([LONG, "Ouvrez https://example.org/" + "a" * 60 + " maintenant."])
        cue = Cue(1, 1000, 3200, "原文", text, "ja")
        (entry,) = json.loads(render_api_subs([cue], wrap, FR))["cues"]
        files = to_screens([cue], wrap, FR)
        assert len(files) == 2
        assert [(s["start_ms"], s["end_ms"]) for s in entry["screens"]] == [
            (c.start_ms, c.end_ms) for c in files
        ]
        for screen, filed in zip(entry["screens"], files, strict=True):
            assert "".join(screen["zh"].split()) == "".join(filed.zh.split())
        ass = render_ass(files, wrap, FR)
        assert ass.count("Dialogue:") == 2 and "\\N{\\q0}" not in ass

    def test_no_screen_is_up_for_less_than_the_shortest_time(self) -> None:
        for ms in (2000, 3000, 3300, 7000):
            for cue in shown(LONG, ms=ms):
                assert cue.end_ms - cue.start_ms >= MIN_SCREEN_MS or cue.end_ms - 1000 == ms

    def test_a_cue_with_no_translation_stays_a_cue(self) -> None:
        cues = to_screens(
            [Cue(3, 0, 900, "原文", "", "ja"), Cue(4, 900, 2000, "原文", "Oui.", "ja")],
            Wrap.SPACES,
            FR,
        )
        assert [(c.id, c.zh) for c in cues] == [(1, ""), (2, "Oui.")]

    def test_two_lines_a_person_broke_stay_as_they_broke_them(self) -> None:
        (cue,) = shown("- Les fichiers sont prêts ?\n- Pas encore.")
        assert cue.zh == "- Les fichiers sont prêts ?\n- Pas encore."

    def test_more_lines_than_a_screen_holds_are_shown_two_at_a_time(self) -> None:
        screens = shown("Le premier\nLe deuxième\nLe troisième\nLe quatrième", ms=4000)
        assert [c.zh for c in screens] == ["Le premier\nLe deuxième", "Le troisième\nLe quatrième"]

    def test_a_long_line_a_person_broke_is_wrapped_and_its_end_stays_a_line_end(self) -> None:
        text = f"{LONG}\nMerci.\nÀ demain."
        screens = shown(text)
        lines = [line for cue in screens for line in cue.zh.split("\n")]
        assert lines[-2:] == ["Merci.", "À demain."]
        assert " ".join(lines[:-2]) == LONG
        assert all(len(c.zh.split("\n")) <= 2 and c.end_ms - c.start_ms >= 1000 for c in screens)
        assert all(width(line) <= 42 for line in lines)

    def test_a_cue_with_no_time_for_screens_keeps_the_lines_a_person_made(self) -> None:
        (cue,) = shown("Un\nDeux\nTrois", ms=1500)
        assert cue.zh == "Un\nDeux\nTrois"

    def test_two_full_lines_a_person_made_are_one_screen(self) -> None:
        text = "a" * 20 + " " + "b" * 21 + "\n" + "c" * 20 + " " + "d" * 21
        (cue,) = shown(text)
        assert cue.zh == text

    @pytest.mark.parametrize("wrap", [Wrap.SPACES, Wrap.THAI])
    def test_the_window_gets_the_lines_a_person_made(self, wrap: Wrap) -> None:
        cue = Cue(1, 0, 6000, "原文", "Un (1)\nDeux\\\nTrois", "ja")
        (entry,) = json.loads(render_api_subs([cue], wrap, FR))["cues"]
        screens = [s["zh"] for s in entry["screens"]]
        assert screens == [c.zh for c in to_screens([cue], wrap, FR)] and len(screens) == 2
        assert "\n".join(screens).split("\n") == ["Un (1)", "Deux\\", "Trois"]

    def test_a_word_wider_than_a_line_is_kept_whole(self) -> None:
        word = "x" * 120
        assert "".join(c.zh for c in shown(word)) == word

    def test_thai_screens_end_at_a_space_when_one_is_near(self) -> None:
        phrase = "เดือนที่แล้วเราเปลี่ยนระบบส่งไฟล์ของทีมงานทั้งหมด"
        screens = shown(" ".join([phrase] * 4), wrap=Wrap.THAI)
        assert len(screens) >= 2
        for cue in screens[:-1]:
            assert cue.zh.endswith(("หมด", "งาน")), cue.zh

    @pytest.mark.parametrize("ms", [3500, 7000, 20000])
    def test_no_thai_line_or_screen_splits_a_word(self, ms: int) -> None:
        screens = shown(THAI_RUN, ms=ms, wrap=Wrap.THAI)
        lines = [line for cue in screens for line in cue.zh.split("\n")]
        assert "".join(lines) == THAI_RUN
        ends = word_ends(THAI_RUN)
        if ends is None:
            pytest.skip("this computer has no Thai dictionary")
        assert set(accumulate(map(len, lines))) <= ends

    @pytest.mark.parametrize("dictionary", [True, False])
    @pytest.mark.parametrize("ms", [1500, 4000, 12000])
    def test_no_thai_line_or_screen_starts_with_a_mark_of_the_word_before(
        self, monkeypatch: pytest.MonkeyPatch, dictionary: bool, ms: int
    ) -> None:
        if not dictionary:
            monkeypatch.setattr(line_breaks, "word_ends", no_dictionary)
        for lead in range(1, 30):
            text = "ก" * lead + " " + " ".join(["ดอกไม้ต่าง ๆ ในสวนและบ้านอื่นๆ ผัก ฯลฯ"] * 3)
            screens = shown(text, ms=ms, wrap=Wrap.THAI)
            for line in (line for cue in screens for line in cue.zh.split("\n")):
                assert not line.startswith(("ๆ", "ฯ")), (lead, line)
            assert "".join(c.zh for c in screens).replace("\n", "").replace(" ", "") == (
                text.replace(" ", "")
            )

    def test_the_window_gets_no_space_to_wrap_at_before_a_thai_repeat_mark(self) -> None:
        text = "ดอกไม้ต่าง ๆ รอบบ้าน และผัก ฯลฯ ในสวน"
        (entry,) = json.loads(
            render_api_subs([Cue(1, 0, 4000, "原文", text, "ja")], Wrap.THAI, FR)
        )["cues"]
        assert entry["zh"] == text
        assert [s["zh"] for s in entry["screens"]] == ["ดอกไม้ต่าง ๆ รอบบ้าน และผัก ฯลฯ ในสวน"]

    def test_a_thai_number_is_not_split_at_its_comma(self) -> None:
        for lead in range(20, 45):
            text = "ก" * lead + "2,000รายการ"
            lines = "\n".join(c.zh for c in shown(text, wrap=Wrap.THAI)).split("\n")
            assert any("2,000" in line for line in lines), lines

    def test_a_thai_stretch_no_dictionary_word_ends_in_still_fits_its_lines(self) -> None:
        screens = shown("ก" * 150, wrap=Wrap.THAI)
        lines = [line for cue in screens for line in cue.zh.split("\n")]
        assert "".join(lines) == "ก" * 150 and all(width(line) <= 42 for line in lines)

    def test_the_wrapping_english_talks_use_in_thai_has_not_changed(self) -> None:
        # `wrap_line` also splits words here: it is what an English talk's Thai files always had
        assert wrap_line(THAI_RUN, Wrap.THAI, 40) == [
            "วันนี้อากาศดีมากเราจึงออกไปเดินเล่นใน",
            "สวนสาธารณะใกล้บ้านแล้วแวะซื้อผลไม้จา",
            "กร้านเล็กๆริมถนนก่อนกลับมาทำอาหารเย็น",
        ]

    @pytest.mark.parametrize("wrap", [Wrap.SPACES, Wrap.THAI])
    def test_any_text_is_kept_whole_and_cut_into_screens_that_fit(self, wrap: Wrap) -> None:
        pick = random.Random(7)
        words = (
            ["เรา", "ส่ง", "ไฟล์", "ทีมงาน", "Perforce", "ใหม่"]
            if wrap is Wrap.THAI
            else ["a", "serveur", "données,", "Perforce.", "internationalisation", "où"]
        )
        for _ in range(60):
            text = " ".join(pick.choices(words, k=pick.randint(1, 45)))
            ms = pick.randint(800, 15000)
            screens = shown(text, ms=ms, wrap=wrap)
            assert "".join(c.zh for c in screens).replace("\n", "").replace(" ", "") == (
                text.replace(" ", "")
            )
            assert screens[0].start_ms == 1000 and screens[-1].end_ms == 1000 + ms
            assert all(
                a.end_ms == b.start_ms and b.start_ms > a.start_ms for a, b in pairwise(screens)
            )
            lines = [cue.zh.split("\n") for cue in screens]
            assert all(width(line) <= 42 for screen in lines for line in screen)
            if any(len(screen) > 2 for screen in lines):
                # only a cue whose time cannot hold enough screens of two lines
                assert len(screens) == max(1, ms // MIN_SCREEN_MS)


class TestAss:
    def cue(self) -> list[Cue]:
        return [Cue(1, 0, 4000, "原文", "x" * 20 + " " + "y" * 20, "ja")]

    def test_a_screen_gives_the_width_a_translated_line_is_wrapped_at(self) -> None:
        assert len(wrap_line(self.cue()[0].zh, Wrap.SPACES, ASS_ZH_LINE_COLUMNS)) == 2
        assert "\\N{\\q0}" in render_ass(self.cue(), Wrap.SPACES)
        assert "\\N{\\q0}" not in render_ass(self.cue(), Wrap.SPACES, FR)
        burned = render_burn_ass(
            self.cue(),
            Wrap.SPACES,
            mode="zh",
            zh_first=True,
            size_ratio=0.05,
            color="#ffffff",
            screen=FR,
        )
        assert "\\N{\\q0}" not in burned

    def test_the_file_names_the_font_of_the_route(self) -> None:
        text = render_ass(self.cue(), Wrap.THAI, Screen(42, ("Leelawadee UI", "Tahoma")))
        assert "Style: Zh,Leelawadee UI," in text and "Style: En,Arial," in text
        assert "Style: Zh,Microsoft JhengHei," in render_ass(self.cue(), Wrap.SPACES, FR)
        assert "Style: Zh,Microsoft JhengHei," in render_ass(self.cue(), Wrap.SPACES)

    def look(self, mode: str, screen: Screen | None) -> SubtitleLook:
        return SubtitleLook(
            "both" if mode == "both" else "en", True, 0.05, "#ffffff", screen=screen
        )

    def test_a_burn_shows_the_screen_of_its_moment_also_after_a_clip_has_begun(
        self, tmp_path: Path
    ) -> None:
        cue = [Cue(1, 0, 12000, "原文", LONG, "ja")]
        _ass_file(tmp_path, cue, Wrap.SPACES, self.look("both", FR), -7000)
        events = [
            line
            for line in (tmp_path / "sub.ass").read_text("utf-8").splitlines()
            if line.startswith("Dialogue:")
        ]
        whole = to_screens(cue, Wrap.SPACES, FR)
        left = [s for s in whole if s.end_ms > 7000]
        assert len(events) == len(left) < len(whole)
        assert (
            left[0].zh.split("\n")[0] in events[0] and whole[0].zh.split("\n")[0] not in events[0]
        )

    def test_a_burn_of_the_japanese_alone_is_not_cut(self, tmp_path: Path) -> None:
        _ass_file(
            tmp_path, [Cue(1, 0, 12000, "原文", LONG, "ja")], Wrap.SPACES, self.look("en", FR), 0
        )
        assert (tmp_path / "sub.ass").read_text("utf-8").count("Dialogue:") == 1


def lookup(*installed: str) -> fonts.Lookup:
    """A machine with these families installed, each of which draws every character."""

    def build(chars: object) -> Callable[[str], tuple[Path, set[str]] | None]:
        def find(family: str) -> tuple[Path, set[str]] | None:
            return (Path(family), set()) if family in installed else None

        return find

    return build


class TestFonts:
    def test_a_route_with_fonts_goes_to_the_first_that_draws_its_text(self) -> None:
        cues = [Cue(1, 0, 1000, "原文", "สวัสดี", "ja")]
        wanted = ROUTES["th"].screen
        assert wanted is not None
        for installed, chosen in (
            (("Leelawadee UI", "Tahoma"), "Leelawadee UI"),
            (("Tahoma",), "Tahoma"),
        ):
            font = fonts.target_font(
                cues, get_language("th"), lookup(*installed), wanted=wanted.fonts
            )
            assert font == chosen

    def test_a_pc_without_a_thai_font_is_told_which_language_and_which_fonts(self) -> None:
        cues = [Cue(1, 0, 1000, "原文", "สวัสดี", "ja")]
        with pytest.raises(fonts.FontMissing) as caught:
            fonts.target_font(
                cues, get_language("th"), lookup(), wanted=("Leelawadee UI", "Tahoma")
            )
        assert "Thai" in str(caught.value) and "Leelawadee UI, Tahoma" in str(caught.value)
        assert [n.params.get("language") for n in notices_of(caught.value)] == ["th"]

    def test_the_latin_routes_keep_the_default_font_without_a_lookup(self) -> None:
        for code in ("es", "fr", "de", "pt", "it", "id"):
            screen = ROUTES[code].screen
            assert screen is not None and screen.fonts == (), code

    def test_the_fonts_of_this_pc_draw_vietnamese_thai_and_russian(self) -> None:
        if not fonts.sys.platform.startswith("win"):
            pytest.skip("the registry of installed fonts is a Windows one")
        for code in ("vi", "th", "ru"):
            screen = ROUTES[code].screen
            assert screen is not None
            extra = "" if code == "th" else " Ệỹ Ёё"
            cues = [Cue(1, 0, 1000, "原文", GOOD[code] + extra, "ja")]
            chosen = fonts.target_font(cues, get_language(code), wanted=screen.fonts)
            assert chosen == screen.fonts[0], code

    def test_a_mac_has_a_thai_font_for_the_windows_one(self) -> None:
        assert fonts.fonts_for(("Leelawadee UI", "Tahoma"), "darwin") == ("Thonburi", "Tahoma")


class WideFakes(Fakes):
    """Answers a French translation long enough to need several screens."""

    word = "mot "
    said = "Une conférence sur la confiance."

    def translate(self, messages: Sequence[Message], temperature: float) -> str:
        self.translate_calls += 1
        entries = json.loads(messages[1]["content"])["translate"]
        out: list[dict[str, object]] = []
        for entry in entries:
            pieces = re.split(r"(\[\[\d+\]\])", entry["ja"])
            text = "".join(
                p
                if re.fullmatch(r"\[\[\d+\]\]", p)
                else (self.word * len(p))[: 3 * len(p)].strip() + "."
                for p in pieces
                if p.strip()
            )
            out.append({"id": entry["id"], "text": text})
        return json.dumps({"translations": out}, ensure_ascii=False)

    def summarize(self, messages: Sequence[Message], temperature: float) -> str:
        if messages[1]["content"].startswith("Part "):
            return good_map(messages)
        doc = json.loads(good_reduce(messages, "en"))
        doc["one_liner"] = self.said
        doc["key_points"] = [self.said]
        for chapter in doc["chapters"]:
            chapter["title"], chapter["summary"] = self.said[:12], self.said
        return json.dumps(doc, ensure_ascii=False)


class ThaiFakes(WideFakes):
    word = "คำ "
    said = "การบรรยายเรื่องความไว้วางใจ"


@pytest.fixture
def french(tmp_path: Path) -> tuple[Path, Path, Settings]:
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x")
    return video, tmp_path / "project", ja_settings(target_lang="fr", summary_en=False)


def fakes(kind: type[WideFakes] = WideFakes) -> WideFakes:
    return kind(words=merge_words([Segment("", 0, 1, tuple(whisper_words("ja")))]))


class TestProject:
    def test_the_files_of_a_french_translation_hold_screens_and_the_project_whole_cues(
        self, french: tuple[Path, Path, Settings]
    ) -> None:
        video, folder, settings = french
        run(video, folder, settings, fakes().ports())
        cues = parse_subs(read_text_file(folder / "subs.fr.json"))
        source = parse_subs(read_text_file(folder / "subs.ja.json"))
        assert [c.id for c in cues] == [c.id for c in source]
        assert all("\n" not in c.zh for c in cues)
        screens = to_screens(cues, Wrap.SPACES, ROUTES["fr"].screen)
        assert len(screens) > len(cues)
        srt = parse_srt(read_text_file(folder / "fr.srt"), "zh")
        assert [(c.start_ms, c.end_ms, c.zh) for c in srt] == [
            (c.start_ms, c.end_ms, c.zh) for c in screens
        ]
        for cue in srt:
            lines = len(cue.zh.split("\n"))
            assert lines <= 2 or cue.end_ms - cue.start_ms < 2 * MIN_SCREEN_MS, cue
        vtt = parse_vtt(read_text_file(folder / "bilingual.en-fr.vtt"), "zh")
        assert len(vtt) == len(screens)
        assert read_text_file(folder / "bilingual.en-fr.ass").count("Dialogue:") == len(screens)
        assert read_text_file(folder / "ja.srt") == render_srt(cues, "en")

    def test_an_edit_writes_the_screens_again(self, french: tuple[Path, Path, Settings]) -> None:
        video, folder, settings = french
        run(video, folder, settings, fakes().ports())
        cues = parse_subs(read_text_file(folder / "subs.fr.json"))
        edited = [Cue(c.id, c.start_ms, c.end_ms, c.src, "Oui.", c.lang) for c in cues]
        save_edited_cues(folder, edited, get_language("fr"))
        assert len(parse_srt(read_text_file(folder / "fr.srt"), "zh")) == len(cues)

    def test_the_api_serves_whole_cues_with_the_screens_of_its_exports(
        self, tmp_path: Path
    ) -> None:
        rig = QueueRig()
        app = create_app(AppConfig(tmp_path / "data", GUARD, rig.resolve))
        video = tmp_path / "talk.mp4"
        video.write_bytes(b"x")
        with open_client(app) as client:
            pid = client.post("/api/projects", json={"video_path": str(video)}).json()["id"]
            store = app.state.projects
            folder = store.folder(pid)
            run(video, folder, ja_settings(target_lang="fr", summary_en=False), fakes().ports())
            base = f"/api/projects/{pid}/subtitles?target_lang=fr"
            cues = client.get(f"{base}&format=json").json()["cues"]
            stored = parse_subs(read_text_file(folder / "subs.fr.json"))
            screens = to_screens(stored, Wrap.SPACES, FR)
            assert [c["zh"] for c in cues] == [c.zh for c in stored]
            assert len(cues) < len(screens)
            assert [
                (part["start_ms"], part["end_ms"], part["zh"])
                for c in cues
                for part in c["screens"]
            ] == [(s.start_ms, s.end_ms, s.zh) for s in screens]
            spoken = client.get(f"{base}&format=json&lang=en").json()["cues"]
            assert not any("screens" in c for c in spoken)
            for fmt in ("srt", "vtt"):
                for lang in ("zh", "bilingual"):
                    text = client.get(f"{base}&format={fmt}&lang={lang}").text
                    assert text.count(" --> ") == len(screens), (fmt, lang)
                source = client.get(f"{base}&format={fmt}&lang=en").text
                assert source.count(" --> ") == len(cues), fmt
            ass = client.get(f"{base}&format=ass&lang=bilingual").text
            assert ass.count("Dialogue:") == len(screens)
            write_playback(folder, Playback(offset_ms=500))
            moved = parse_srt(client.get(f"{base}&format=srt&lang=zh").text, "zh")
            assert moved[1].start_ms == screens[1].start_ms + 500

    def test_a_still_and_a_burn_of_the_api_use_the_screen_of_the_route(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        looks: list[SubtitleLook] = []

        def still(video: Path, at: float, out: Path, *, burn: Any = None) -> None:
            looks.append(burn[2])
            out.write_bytes(b"png")

        def start(book: BurnBook, video: Path, out: Path, **kwargs: Any) -> BurnJob:
            looks.append(kwargs["look"])
            return BurnJob("1", out, state="done")

        monkeypatch.setattr(render, "still", still)
        monkeypatch.setattr(BurnBook, "start", start)
        rig = QueueRig()
        app = create_app(AppConfig(tmp_path / "data", GUARD, rig.resolve, probe=lambda _p: 60.0))
        video = tmp_path / "talk.mp4"
        video.write_bytes(b"x")
        with open_client(app) as client:
            pid = client.post("/api/projects", json={"video_path": str(video)}).json()["id"]
            folder = app.state.projects.folder(pid)
            for code, made in (("zh-TW", target_fakes()), ("th", fakes(ThaiFakes))):
                run(video, folder, ja_settings(target_lang=code, summary_en=False), made.ports())
                body = {"time_s": 1, "burn": True, "lang": code}
                shot = client.post(f"/api/projects/{pid}/screenshot", json=body)
                assert shot.status_code == 200, shot.text
                clip = {"lang": code, "end_s": 5}
                burned = client.post(f"/api/projects/{pid}/burn", json=clip)
                assert burned.status_code == 202, burned.text
        wanted = ROUTES["th"].screen
        assert [(look.screen, look.target_font) for look in looks] == [
            (None, "Microsoft JhengHei"),
            (None, "Microsoft JhengHei"),
            (wanted, "Leelawadee UI"),
            (wanted, "Leelawadee UI"),
        ]

    def test_new_cutting_rules_would_export_the_nine_again_and_nothing_else(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pairs = [(ja_settings, "fr"), (ja_settings, "zh-TW"), (ja_settings, "ko")]
        before = [derive_keys(make(target_lang=code)) for make, code in pairs]
        monkeypatch.setattr(pipeline, "SCREEN_RULES", pipeline.SCREEN_RULES + 1)
        after = [derive_keys(make(target_lang=code)) for make, code in pairs]
        changed = [
            sorted(step for step in a if a[step] != b[step])
            for a, b in zip(before, after, strict=True)
        ]
        assert changed == [["export"], [], []]

    def test_the_api_leaves_the_line_breaks_of_a_thai_screen_to_the_window(
        self, tmp_path: Path
    ) -> None:
        rig = QueueRig()
        app = create_app(AppConfig(tmp_path / "data", GUARD, rig.resolve))
        video = tmp_path / "talk.mp4"
        video.write_bytes(b"x")
        with open_client(app) as client:
            pid = client.post("/api/projects", json={"video_path": str(video)}).json()["id"]
            folder = app.state.projects.folder(pid)
            run(
                video,
                folder,
                ja_settings(target_lang="th", summary_en=False),
                fakes(ThaiFakes).ports(),
            )
            base = f"/api/projects/{pid}/subtitles?target_lang=th"
            cues = client.get(f"{base}&format=json").json()["cues"]
            exported = client.get(f"{base}&format=srt&lang=zh").text
        parts = [part["zh"] for c in cues for part in c["screens"]]
        assert len(parts) > len(cues) and not any("\n" in text for text in parts)
        blocks = exported.strip().split("\n\n")
        assert len(blocks) == len(parts)
        assert any(len(block.split("\n")) == 4 for block in blocks)

    def test_the_ass_files_of_a_thai_translation_name_its_font(self, tmp_path: Path) -> None:
        rig = QueueRig()
        app = create_app(AppConfig(tmp_path / "data", GUARD, rig.resolve))
        video = tmp_path / "talk.mp4"
        video.write_bytes(b"x")
        with open_client(app) as client:
            pid = client.post("/api/projects", json={"video_path": str(video)}).json()["id"]
            folder = app.state.projects.folder(pid)
            settings = ja_settings(target_lang="th", summary_en=False)
            run(video, folder, settings, fakes(ThaiFakes).ports())
            base = f"/api/projects/{pid}/subtitles?target_lang=th"
            served = client.get(f"{base}&format=ass&lang=bilingual").text
        written = read_text_file(folder / "bilingual.en-th.ass")
        for text in (written, served):
            assert "Style: Zh,Leelawadee UI," in text and "Style: En,Arial," in text


def test_a_very_long_cue_is_cut_without_delay() -> None:
    """The window asks for the screens of every cue whenever it reads a project's subtitles. The
    first search took more than 8 s for this one."""
    cue = Cue(1, 0, 60_000, "原文", "ดอกไม้" * 200, "ja")
    began = time.perf_counter()
    screens = to_screens([cue], Wrap.THAI, Screen(42))
    assert time.perf_counter() - began < 3.0
    assert "".join(c.zh for c in screens).replace("\n", "") == cue.zh
