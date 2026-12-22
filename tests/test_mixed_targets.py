"""A talk in Japanese and English translated into the targets after Traditional Chinese: each cue
goes by the route of the language it was spoken in, and a cue spoken in the target is its own
translation.

Every sentence below is invented.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from test_mixed import MIXED_SETTINGS, mixed_words
from test_pipeline import Fakes
from test_summarize import good_map, good_reduce

from backend.core import pipeline, translate
from backend.core.languages import LANGUAGES
from backend.core.languages import get as get_language
from backend.core.model import Cue
from backend.core.source_langs import ENGLISH_SOURCE, JAPANESE_SOURCE, MIXED_SOURCE
from backend.core.subtitle_io import parse_subs, read_text_file
from backend.core.target_routes import OnFailure, Screen
from backend.core.translate import Failure
from backend.llm.client import Message

TARGETS = ("zh-CN", "en", "ko", "es", "fr", "de", "pt", "it", "ru", "vi", "th", "id")
WIDE = ("es", "fr", "de", "pt", "it", "ru", "vi", "th", "id")
JA = "カメラの設定を変えました。"
EN = "Then we changed the settings of the camera."


def routed(code: str) -> translate.SourceLanguage:
    return MIXED_SOURCE.toward(get_language(code))


def reply(entries: Sequence[tuple[int, str]]) -> str:
    out = [{"id": cue_id, "text": text} for cue_id, text in entries]
    return json.dumps({"translations": out}, ensure_ascii=False)


def asked_ids(messages: Sequence[Message]) -> list[int]:
    return [entry["id"] for entry in json.loads(messages[1]["content"])["translate"]]


class TestRows:
    def test_a_mixed_talk_reaches_every_target_both_of_its_languages_reach(self) -> None:
        assert MIXED_SOURCE.allowed_targets() == "zh-TW, " + ", ".join(TARGETS)
        assert not MIXED_SOURCE.supports(get_language("ja"))
        for code in TARGETS:
            lang = get_language(code)
            assert JAPANESE_SOURCE.supports(lang)
            assert code == "en" or ENGLISH_SOURCE.supports(lang)

    def test_every_new_target_is_experimental_and_traditional_chinese_is_not(self) -> None:
        assert [c for c in TARGETS if not MIXED_SOURCE.experimental(get_language(c))] == []
        assert not MIXED_SOURCE.experimental(get_language("zh-TW"))

    def test_traditional_chinese_is_the_mixed_source_itself(self) -> None:
        assert MIXED_SOURCE.toward(get_language("zh-TW")) is MIXED_SOURCE
        assert MIXED_SOURCE.of("ja") is JAPANESE_SOURCE and MIXED_SOURCE.of("en") is ENGLISH_SOURCE

    @pytest.mark.parametrize("code", TARGETS)
    def test_each_cue_goes_by_the_route_of_its_own_language(self, code: str) -> None:
        lang = get_language(code)
        source = routed(code)
        assert source.mixed and source.code == "ja+en" and source.files == MIXED_SOURCE.files
        assert source.of("ja") == JAPANESE_SOURCE.toward(lang)
        assert source.of("en") is ENGLISH_SOURCE

    def test_a_japanese_cue_keeps_the_length_limit_j9_measured_for_its_target(self) -> None:
        limits = {}
        for code in TARGETS:
            density = routed(code).of("ja").density
            assert density is not None
            limits[code] = density.max_per_en_char
        assert limits == {
            "zh-CN": 1.4,
            "en": 4.2,
            "ko": 1.9,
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

    def test_an_english_cue_keeps_the_length_limit_of_an_english_talk(self) -> None:
        limits = {}
        for code in TARGETS:
            if code == "en":
                continue
            assert routed(code).of("en").density is None
            limits[code] = get_language(code).density.max_per_en_char
        assert limits == {
            "zh-CN": 1.2,
            "ko": 1.4,
            "es": 2.2,
            "fr": 2.2,
            "de": 2.2,
            "pt": 2.2,
            "it": 2.2,
            "ru": 2.2,
            "vi": 2.2,
            "th": 2.2,
            "id": 2.2,
        }

    def test_a_failed_japanese_cue_into_korean_falls_back_to_english_and_others_are_empty(
        self,
    ) -> None:
        japanese = {code: routed(code).of("ja").on_failure for code in TARGETS}
        assert japanese.pop("ko") is OnFailure.ENGLISH_PIVOT
        assert set(japanese.values()) == {OnFailure.LEAVE_EMPTY}
        assert {routed(code).of("en").on_failure for code in TARGETS} == {OnFailure.KEEP_SOURCE}

    def test_the_nine_written_in_words_cut_their_subtitles_into_screens(self) -> None:
        cut = {c for c, lang in LANGUAGES.items() if MIXED_SOURCE.toward(lang).screen}
        assert cut == set(WIDE)
        assert routed("th").screen == Screen(42, ("Leelawadee UI", "Tahoma"))

    @pytest.mark.parametrize("code", TARGETS)
    def test_the_notes_prompt_names_both_languages_and_the_target(self, code: str) -> None:
        source = routed(code)
        assert source.summary_map == "summarize_map_ja_en_to.md"
        notes = (Path("backend/core/prompts") / source.summary_map).read_text(encoding="utf-8")
        for mark, text in source.summary_marks.items():
            notes = notes.replace(mark, text)
        assert "spoken in Japanese and English" in notes and "<<" not in notes
        assert "an interpreter repeating in English" in notes
        assert "Never leave kana in a note." in notes
        if code not in ("zh-CN", "ko"):
            assert f"Write every field in {get_language(code).name}, never in Japanese." in notes

    @pytest.mark.parametrize("code", TARGETS)
    def test_a_note_with_kana_left_in_it_is_refused(self, code: str) -> None:
        assert routed(code).problem("カメラの話") is not None


class TestRun:
    def run(
        self, code: str, answer: dict[int, str], failures: list[Failure] | None = None
    ) -> tuple[list[Cue], list[str]]:
        asked: list[str] = []

        def chat(messages: Sequence[Message], temperature: float) -> str:
            system = messages[0]["content"]
            asked.append(system)
            if "into English." in system and code != "en":
                return reply([(i, "We changed the settings.") for i in asked_ids(messages)])
            return reply([(i, answer[i]) for i in asked_ids(messages)])

        cues = translate.run(
            [Cue(1, 0, 3000, JA, lang="ja"), Cue(2, 3000, 6000, EN, lang="en")],
            chat,
            keep_english=True,
            sleep=lambda _s: None,
            lang=get_language(code),
            source=MIXED_SOURCE,
            on_failure=(failures if failures is not None else []).append,
        )
        return cues, asked

    def test_an_english_translation_keeps_the_english_cues_as_said(self) -> None:
        cues, asked = self.run("en", {1: "I changed the camera settings."})
        assert [c.zh for c in cues] == ["I changed the camera settings.", EN]
        assert len(asked) == 1 and "The Japanese comes from speech recognition" in asked[0]

    def test_each_cue_is_asked_with_the_prompt_of_its_own_language(self) -> None:
        spanish = {1: "Cambié la configuración de la cámara.", 2: "Luego cambiamos la cámara."}
        cues, asked = self.run("es", spanish)
        assert [c.zh for c in cues] == list(spanish.values())
        assert all("into Spanish" in system for system in asked)
        assert ["Japanese comes from" in s for s in asked] == [True, False]
        assert ["English comes from" in s for s in asked] == [False, True]

    def test_kana_left_in_the_reply_to_a_japanese_cue_is_refused_and_left_empty(self) -> None:
        failures: list[Failure] = []
        cues, _ = self.run("es", {1: "Cambié la カメラ.", 2: "Luego cambiamos."}, failures)
        assert [c.zh for c in cues] == ["", "Luego cambiamos."]
        assert failures == [Failure(1, english=False)]

    def test_a_failed_japanese_cue_into_korean_shows_the_english_of_the_japanese_route(
        self,
    ) -> None:
        failures: list[Failure] = []
        korean = {1: "카메라 設定을 바꿨습니다.", 2: "그다음 설정을 바꿨습니다."}
        cues, asked = self.run("ko", korean, failures)
        assert [c.zh for c in cues] == ["We changed the settings.", "그다음 설정을 바꿨습니다."]
        assert failures == [Failure(1, english=True)]
        pivot = [s for s in asked if "into English." in s]
        assert pivot and all("The Japanese comes from speech recognition" in s for s in pivot)

    def test_a_failed_english_cue_keeps_its_english_as_an_english_talk_does(self) -> None:
        failures: list[Failure] = []
        cues, _ = self.run("th", {1: "ฉันเปลี่ยนการตั้งค่ากล้อง", 2: "Then we changed it all."}, failures)
        assert cues[1].zh == EN and failures == [Failure(2, english=False)]

    def test_a_cue_already_translated_is_not_asked_again(self) -> None:
        def chat(messages: Sequence[Message], temperature: float) -> str:
            raise AssertionError("nothing is left to ask")

        done = [Cue(1, 0, 3000, JA, "Cambié la cámara.", "ja"), Cue(2, 3000, 6000, EN, lang="en")]
        cues = translate.run(done, chat, lang=get_language("en"), source=MIXED_SOURCE)
        assert [c.zh for c in cues] == ["Cambié la cámara.", EN]


class MixedTargetFakes(Fakes):
    """Answers a Japanese or an English cue in the target's script, and the summary in English."""

    def translate(self, messages: Sequence[Message], temperature: float) -> str:
        self.translate_calls += 1
        system = messages[0]["content"]
        self.asked.append(system)
        sample = "번역 " if "into Korean" in system else "word "
        entries = json.loads(messages[1]["content"])["translate"]
        out: list[dict[str, object]] = []
        for entry in entries:
            pieces = re.split(r"(\[\[\d+\]\])", entry.get("ja") or entry["en"])
            text = "".join(
                p
                if re.fullmatch(r"\[\[\d+\]\]", p)
                else (sample * len(p))[: max(4, len(p) // 2)].strip() + "."
                for p in pieces
                if p.strip()
            )
            out.append({"id": entry["id"], "text": text})
        return json.dumps({"translations": out}, ensure_ascii=False)

    def summarize(self, messages: Sequence[Message], temperature: float) -> str:
        korean = "Korean" in messages[0]["content"]
        if messages[1]["content"].startswith("Part "):
            self.asked.append(messages[0]["content"])
            notes = json.loads(good_map(messages))
            for point in notes["points"] if korean else ():
                point["text"] = "카메라 이야기입니다."
            return json.dumps(notes, ensure_ascii=False)
        doc = json.loads(good_reduce(messages, "en"))
        if korean:
            doc["one_liner"] = doc["key_points"][0] = "이 발표는 카메라를 다룹니다."
            for chapter in doc["chapters"]:
                chapter["title"] = chapter["summary"] = "카메라"
        return json.dumps(doc, ensure_ascii=False)


class TestPipeline:
    @pytest.mark.parametrize("code", ["en", "ko"])
    def test_a_mixed_project_is_translated_exported_and_summarised(
        self, tmp_path: Path, code: str
    ) -> None:
        video, folder = tmp_path / "talk.mp4", tmp_path / "project"
        video.write_bytes(b"x")
        fakes = MixedTargetFakes(words=mixed_words())
        pipeline.run(video, folder, replace(MIXED_SETTINGS, target_lang=code), fakes.ports())
        files = get_language(code).files
        for name in ("subs.src.json", "src.srt", files.subs, files.srt, files.ass, files.summary):
            assert (folder / name).is_file(), name
        assert not (folder / "subs.zh-TW.json").exists()
        cues = parse_subs(read_text_file(folder / files.subs))
        assert {c.lang for c in cues} == {"ja", "en"} and all(c.zh for c in cues)
        english = [c for c in cues if c.lang == "en"]
        if code == "en":
            assert all(c.zh == c.src for c in english)
        else:
            assert all(re.search("[가-힣]", c.zh) for c in cues)
        assert any("spoken in Japanese and English" in text for text in fakes.asked)
