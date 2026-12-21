"""Recognising one part of a video again: only the part changes, every other cue keeps its text,
translation and edits under its new id, and one undo puts it all back."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from rerun_support import Engines, Studio, codes, contents, studio, without
from test_api import events, wait_status
from test_pipeline import SETTINGS, talk_words

from backend.core import project_folders, redo_files, redo_range
from backend.core.audio import wav_duration_ms
from backend.core.jobs import JobOptions
from backend.core.model import Cue, Word
from backend.core.pipeline import LlmSession, Ports, Settings
from backend.core.redo_range import Span
from backend.core.vad import Chunk

HOLE = (2, 3)
"""The sentences the first recognition missed: from 6 s to 10.6 s of the 15 s talk."""


def heard_with_a_hole() -> list[Word]:
    return [w for w in talk_words(5) if w.start_ms // 3000 not in HOLE]


def cue(id: int, start: int, end: int, src: str = "a", zh: str = "") -> Cue:
    return Cue(id, start, end, src, zh)


def test_a_part_widens_to_every_cue_it_touches_and_a_hole_stays_as_chosen() -> None:
    cues = [cue(1, 0, 2000), cue(2, 2000, 4000), cue(3, 3900, 6000), cue(4, 9000, 11000)]

    assert redo_range.expand(cues, 2500, 2600) == Span(2000, 6000)
    assert redo_range.expand(cues, 6500, 8500) == Span(6500, 8500)
    assert redo_range.expand(cues, 1999, 2000) == Span(0, 2000)


def test_chunks_cover_the_part_and_a_second_each_side_with_no_chunk_over_28_s() -> None:
    chunks = redo_range.chunks_for(Span(10_000, 100_000), 600_000)

    assert chunks[0].start_ms == 9_000 and chunks[-1].end_ms == 101_000
    assert all(c.duration_ms <= 28_000 for c in chunks)
    assert all(a.end_ms - b.start_ms == 500 for a, b in zip(chunks, chunks[1:], strict=False))
    assert redo_range.chunks_for(Span(0, 3000), 2500) == [redo_range.Chunk(0, 2500)]


def test_only_words_whose_middle_is_in_the_part_are_kept_and_cut_to_it() -> None:
    words = [
        Word("out", 0, 980),
        Word("edge", 900, 1300),
        Word("in", 1500, 1800),
        Word("late", 2900, 3400),
    ]

    kept = redo_range.words_in(words, Span(1000, 3000))

    assert [(w.text, w.start_ms, w.end_ms) for w in kept] == [
        ("edge", 1000, 1300),
        ("in", 1500, 1800),
    ]


def test_a_splice_numbers_in_time_order_and_maps_every_cue_that_stays() -> None:
    old = [cue(1, 0, 1000, zh="一"), cue(2, 2000, 3000, zh="二"), cue(3, 5000, 6000, zh="三")]
    made = [cue(1, 2000, 2400, "new"), cue(2, 2500, 3500, "new2")]

    cut = redo_range.splice(old, Span(2000, 3500), made)

    assert [(c.id, c.src, c.zh) for c in cut.cues] == [
        (1, "a", "一"),
        (2, "new", ""),
        (3, "new2", ""),
        (4, "a", "三"),
    ]
    assert cut.ids == {1: 1, 3: 4}
    assert cut.made == {2, 3}
    carried = cut.carry(
        [cue(1, 0, 900, zh="edited"), cue(2, 2000, 3000, zh="二"), cue(3, 5000, 6000, zh="三")]
    )
    assert [(c.id, c.end_ms, c.zh) for c in carried] == [
        (1, 900, "edited"),
        (2, 2400, ""),
        (3, 3500, ""),
        (4, 6000, "三"),
    ]


def test_new_cues_follow_the_segmenter_and_stay_inside_the_part() -> None:
    made = redo_range.make_cues(talk_words(1), SETTINGS, Span(0, 1500))

    assert made and all(0 <= c.start_ms <= c.end_ms <= 1500 for c in made)
    assert " ".join(c.src for c in made).startswith("Sentence")


def a_project_with_a_hole(made: Studio) -> None:
    made.engines.spoken = heard_with_a_hole()
    made.translate(target_lang="ko")
    made.translate()


def subs(folder: Path, name: str) -> list[dict[str, Any]]:
    return json.loads((folder / name).read_text(encoding="utf-8"))["cues"]


def plan(made: Studio, start: int, end: int) -> Any:
    return made.client.get(
        f"/api/projects/{made.pid}/redo-range/plan", params={"start_ms": start, "end_ms": end}
    )


def redo(made: Studio, start: int, end: int) -> dict[str, Any]:
    response = made.client.post(
        f"/api/projects/{made.pid}/redo-range", json={"start_ms": start, "end_ms": end}
    )
    assert response.status_code == 202, response.text
    return response.json()


def redo_to_end(made: Studio, start: int, end: int) -> tuple[str, dict[str, Any]]:
    return events(made.client, redo(made, start, end)["id"])[-1]


def undo(made: Studio) -> dict[str, Any]:
    response = made.client.post(f"/api/projects/{made.pid}/redo-range/undo")
    assert response.status_code == 200, response.text
    return response.json()


def test_a_hole_is_filled_and_every_other_cue_keeps_its_translation_and_edits(
    tmp_path: Path,
) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        before = {
            name: subs(made.live, name)
            for name in ("subs.en.json", "subs.zh-TW.json", "subs.ko.json")
        }
        last = before["subs.zh-TW.json"][-1]
        made.edit_first_cue("改過的字幕")
        url = f"/api/projects/{made.pid}/subtitles?target_lang=zh-TW"
        cues = made.client.get(f"{url}&format=json").json()["cues"]
        cues[-1]["zh"] = "最後一句"
        assert made.client.put(url, json={"cues": cues}).status_code == 200
        summary = (made.live / "summary.md").read_bytes()
        planned = plan(made, 6000, 9000).json()
        made.engines.spoken = talk_words(5)
        made.engines.translated.clear()

        kind, done = redo_to_end(made, 6000, 9000)

        after = {name: subs(made.live, name) for name in before}
        edited = made.client.get(f"/api/projects/{made.pid}/edits?target_lang=zh-TW").json()
        project = made.project()
        srt = (made.live / "zh-TW.srt").read_text(encoding="utf-8")

    assert planned == {
        "start_ms": 6000,
        "end_ms": 9000,
        "cues_replaced": 0,
        "edits_replaced": 0,
        "languages": ["zh-TW", "ko"],
        "summary_exists": True,
        "can_undo": False,
        "undo": None,
    }
    assert kind == "done", done
    assert (done["start_ms"], done["end_ms"], done["cues_before"]) == (6000, 9000, 0)
    assert done["cues_after"] >= 1 and done["summary_stale"] is True
    new = done["cues_after"]
    for name, now in after.items():
        assert [c["id"] for c in now] == list(range(1, len(before[name]) + new + 1)), name
        assert [c["start_ms"] for c in now] == sorted(c["start_ms"] for c in now), name
        made_here = [c for c in now if 6000 <= c["start_ms"] < 9000]
        assert len(made_here) == new and all("number" in c["en"] for c in made_here), name
    zh = after["subs.zh-TW.json"]
    assert zh[0]["zh"] == "改過的字幕"
    assert zh[-1]["zh"] == "最後一句" and zh[-1]["en"] == last["en"]
    assert all(c["zh"] for c in zh) and all(c["zh"] for c in after["subs.ko.json"])
    assert edited == {"ids": [1, len(zh)]}
    assert sorted(set(made.engines.translated)) == ["ko", "zh-TW"]
    assert summary == (made.live / "summary.md").read_bytes()
    assert project["languages"]["zh-TW"]["translate"]["status"] == "done"
    assert zh[2]["zh"].rstrip("。") in srt.replace("\n", "")


def test_an_edit_inside_the_part_is_counted_and_replaced(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        made.engines.spoken = talk_words(3)
        made.translate()
        made.edit_first_cue("我改的")
        planned = plan(made, 100, 200).json()
        made.engines.spoken = [Word("Hello", 0, 400), Word("there.", 500, 900), *talk_words(3)[4:]]

        kind, _ = redo_to_end(made, 100, 200)

        edited = made.client.get(f"/api/projects/{made.pid}/edits?target_lang=zh-TW").json()
        first = subs(made.live, "subs.zh-TW.json")[0]

    assert (planned["start_ms"], planned["cues_replaced"], planned["edits_replaced"]) == (0, 1, 1)
    assert kind == "done"
    assert edited == {"ids": []}
    assert first["en"].startswith("Hello") and first["zh"] != "我改的"


def test_no_words_in_the_part_changes_nothing_and_says_so(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        old = contents(made.live)

        kind, data = redo_to_end(made, 6000, 9000)

        files = contents(made.live)
        left = sorted(p.name for p in made.live.iterdir() if p.is_dir())

    assert kind == "failed"
    assert [n["code"] for n in data["error_notices"]] == ["redo.noSpeech"]
    assert files == old
    assert left == []


@pytest.mark.parametrize("error", ["asr_error", "fail_translation_into"])
def test_an_engine_that_fails_leaves_the_project_as_it_was(tmp_path: Path, error: str) -> None:
    engines = Engines()
    with studio(tmp_path, engines) as made:
        a_project_with_a_hole(made)
        old = contents(made.live)
        engines.spoken = talk_words(5)
        if error == "asr_error":
            engines.asr_error = RuntimeError("the engine crashed")
        else:
            engines.fail_translation_into = "ko"

        kind, data = redo_to_end(made, 6000, 9000)

        files = contents(made.live)
        can_undo = plan(made, 0, 1000).json()["can_undo"]

    assert kind == "failed" and data["step"] == ("asr" if error == "asr_error" else "translate")
    assert files == old
    assert can_undo is False


def test_a_cancel_during_recognition_leaves_the_project_as_it_was(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        old = contents(made.live)
        made.engines.spoken = talk_words(5)
        made.engines.hold_asr = True
        made.engines.in_asr.clear()
        job = redo(made, 6000, 9000)
        assert made.engines.in_asr.wait(10)

        made.cancel(job["id"])

        files = contents(made.live)

    assert files == old


def test_undo_puts_every_file_back_once(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        made.edit_first_cue("改過的字幕")
        old = contents(made.live)
        made.engines.spoken = talk_words(5)
        assert redo_to_end(made, 6000, 9000)[0] == "done"
        changed = contents(made.live)
        planned = plan(made, 0, 1000).json()

        first = undo(made)
        files = contents(made.live)
        second = undo(made)
        after = plan(made, 0, 1000).json()

    assert changed != old
    assert planned["can_undo"] is True
    assert (planned["undo"]["start_ms"], planned["undo"]["end_ms"]) == (6000, 9000)
    assert first == {"restored": True, "start_ms": 6000, "end_ms": 9000}
    assert files == old
    assert second["restored"] is False
    assert [n["code"] for n in second["notices"]] == ["redo.noUndo"]
    assert after["can_undo"] is False


@pytest.mark.parametrize("later", ["edit", "new language"])
def test_a_later_change_to_the_subtitles_ends_the_undo(tmp_path: Path, later: str) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        made.engines.spoken = talk_words(5)
        assert redo_to_end(made, 6000, 9000)[0] == "done"
        if later == "edit":
            made.edit_first_cue("後來改的")
        else:
            made.translate(target_lang="ja")
        changed = contents(made.live)

        planned = plan(made, 0, 1000).json()
        tried = undo(made)
        files = contents(made.live)

    assert planned["can_undo"] is False and planned["undo"] is None
    assert tried["restored"] is False
    assert files == changed


def test_a_summary_made_again_keeps_the_undo(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        old = contents(made.live)
        made.engines.spoken = talk_words(5)
        assert redo_to_end(made, 6000, 9000)[0] == "done"

        made.translate(summary_only=True)
        undone = undo(made)
        files = contents(made.live)

    assert undone["restored"] is True
    summary = ("project.json", "summary.md")
    assert without(files, *summary) == without(old, *summary)


def test_a_second_part_replaces_the_undo_of_the_first(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        made.engines.spoken = talk_words(5)
        assert redo_to_end(made, 6000, 9000)[0] == "done"
        between = contents(made.live)
        assert redo_to_end(made, 9000, 10_000)[0] == "done"

        assert undo(made)["start_ms"] == 9000
        files = contents(made.live)

    assert files == between


def test_refusals_come_with_their_notices(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        untranslated = plan(made, 0, 1000)
        a_project_with_a_hole(made)
        backwards = plan(made, 5000, 4000)
        made.engines.spoken = talk_words(5)
        made.engines.hold_asr = True
        made.engines.in_asr.clear()
        job = redo(made, 6000, 9000)
        assert made.engines.in_asr.wait(10)
        busy = plan(made, 6000, 9000)
        again = made.client.post(
            f"/api/projects/{made.pid}/redo-range", json={"start_ms": 0, "end_ms": 10}
        )
        undo_busy = made.client.post(f"/api/projects/{made.pid}/redo-range/undo")
        made.cancel(job["id"])
        made.video.unlink()
        gone = plan(made, 6000, 9000)

    assert (untranslated.status_code, codes(untranslated)) == (409, ["cues.noSubtitles"])
    assert (backwards.status_code, codes(backwards)) == (422, ["redo.rangeBad"])
    assert (busy.status_code, codes(busy)) == (409, ["cues.jobUsing"])
    assert again.status_code == 409
    assert (undo_busy.status_code, codes(undo_busy)) == (409, ["cues.jobUsing"])
    assert (gone.status_code, codes(gone)) == (422, ["video.gone"])


def test_the_job_is_named_and_its_progress_never_goes_back(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        made.engines.spoken = talk_words(5)
        job = redo(made, 6000, 9000)
        seen = events(made.client, job["id"])
        described = wait_status(made.client, job["id"], "done")

    shares = [data["overall"] for kind, data in seen if kind == "progress"]
    assert job["kind"] == described["kind"] == "redo_range"
    assert shares == sorted(shares) and shares[-1] <= 1
    assert {data["step"] for kind, data in seen if kind == "progress"} >= {"asr", "translate"}


def files_of(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


def a_folder(tmp_path: Path) -> Path:
    live = tmp_path / "live"
    live.mkdir()
    (live / "a.json").write_text("old a", encoding="utf-8")
    (live / "b.json").write_text("old b", encoding="utf-8")
    return live


def test_a_change_that_stops_before_it_is_decided_is_dropped(tmp_path: Path) -> None:
    live = a_folder(tmp_path)
    staging = redo_files.stage(live, ["a.json", "b.json"])
    (staging / "a.json").write_text("new a", encoding="utf-8")
    (live / redo_files.UNDO_NEXT).mkdir()

    redo_files.settle(live)

    assert files_of(live) == {"a.json": b"old a", "b.json": b"old b"}
    assert sorted(p.name for p in live.iterdir() if p.is_dir()) == []


def test_a_change_that_stops_after_it_is_decided_is_finished_and_can_be_undone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = a_folder(tmp_path)
    staging = redo_files.stage(live, ["a.json", "b.json", "c.json"])
    (staging / "a.json").write_text("new a", encoding="utf-8")
    (staging / "b.json").unlink()
    (staging / "c.json").write_text("new c", encoding="utf-8")

    def killed(live: Path) -> None:
        raise OSError("the service was stopped")

    monkeypatch.setattr(redo_files, "_apply_or_put_back", killed)
    with pytest.raises(OSError):
        redo_files.commit(live, ["a.json", "b.json", "c.json"], redo_files.Undo(1, 2, 3))
    monkeypatch.undo()
    assert files_of(live) == {"a.json": b"old a", "b.json": b"old b"}

    redo_files.settle(live)
    redo_files.settle(live)

    assert files_of(live) == {"a.json": b"new a", "c.json": b"new c"}
    assert redo_files.last(live) == redo_files.Undo(1, 2, 3)
    assert redo_files.undo(live) == redo_files.Undo(1, 2, 3)
    assert files_of(live) == {"a.json": b"old a", "b.json": b"old b"}
    assert redo_files.undo(live) is None


def test_an_undo_that_stops_halfway_is_finished_by_the_next_call(tmp_path: Path) -> None:
    live = a_folder(tmp_path)
    staging = redo_files.stage(live, ["a.json"])
    (staging / "a.json").write_text("new a", encoding="utf-8")
    redo_files.commit(live, ["a.json"], redo_files.Undo(1, 2, 3))
    (live / redo_files.PREVIOUS).rename(live / redo_files.RESTORE)

    redo_files.settle(live)

    assert files_of(live)["a.json"] == b"old a"
    assert redo_files.last(live) is None


def test_a_deleted_project_takes_its_undo_folder_with_it(tmp_path: Path) -> None:
    live = a_folder(tmp_path)
    (live / "project.json").write_text("{}", encoding="utf-8")
    staging = redo_files.stage(live, ["subs.en.json"])
    (staging / "subs.en.json").write_text("[]", encoding="utf-8")
    redo_files.commit(live, ["subs.en.json"], redo_files.Undo(1, 2, 3))

    stays = project_folders.files_that_stay(live, project_folders.Video())

    assert live / redo_files.PREVIOUS not in stays


def test_a_mixed_talk_gets_cues_in_each_language_by_its_own_rules() -> None:
    from test_mixed import MIXED_SETTINGS, mixed_words

    words = mixed_words()
    span = Span(words[0].start_ms, words[-1].end_ms)

    made = redo_range.make_cues(words, MIXED_SETTINGS, span)

    assert {c.lang for c in made} == {"ja", "en"}
    assert all(span.start_ms <= c.start_ms <= c.end_ms <= span.end_ms for c in made)


class HeardChunks(Engines):
    def __init__(self) -> None:
        super().__init__()
        self.chunks: list[list[Chunk]] = []

    def _transcribe(
        self,
        source: str,
        wav: Path,
        chunks: Sequence[Chunk],
        progress: Callable[[float], None],
        cancel: threading.Event,
    ) -> list[Word]:
        self.chunks.append(list(chunks))
        return super()._transcribe(source, wav, chunks, progress, cancel)


def test_the_part_goes_to_the_engine_in_fixed_chunks_with_no_voice_detection(
    tmp_path: Path,
) -> None:
    engines = HeardChunks()
    with studio(tmp_path, engines) as made:
        a_project_with_a_hole(made)
        engines.spoken = talk_words(5)

        assert redo_to_end(made, 6000, 9000)[0] == "done"

    assert engines.chunks[-1] == redo_range.chunks_for(Span(6000, 9000), 15_000)
    assert engines.chunks[-1] == [Chunk(5000, 10_000)]


class MixedTalk(Engines):
    @contextmanager
    def _open_llm(self, target: str, source: str, cancel: threading.Event) -> Generator[LlmSession]:
        from test_mixed import MixedFakes

        talk = MixedFakes()
        yield LlmSession(talk.translate, talk.summarize)


def test_a_mixed_talk_fills_its_hole_through_the_job(tmp_path: Path) -> None:
    from test_mixed import mixed_words

    words = mixed_words()
    with studio(tmp_path, MixedTalk()) as made:
        made.engines.spoken = [w for w in words if not 4500 <= w.start_ms < 9000]
        made.translate(source_lang="ja+en")
        before = subs(made.live, "subs.src.json")
        made.engines.spoken = words

        kind, done = redo_to_end(made, 4600, 8900)

        after = subs(made.live, "subs.src.json")
        zh = subs(made.live, "subs.zh-TW.json")

    filled = [c for c in after if 4500 <= c["start_ms"] < 9000]
    assert kind == "done", done
    assert len(after) == len(before) + done["cues_after"] == len(zh)
    assert {c.get("lang", "en") for c in filled} == {"ja", "en"}
    assert all(c["zh"] for c in zh)


def test_failed_cues_and_term_fixes_move_to_the_new_ids(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        last = len(subs(made.live, "subs.zh-TW.json"))
        failures = made.live / "failures.zh-TW.json"
        failures.write_text(json.dumps({"failed": [1, last], "english": []}), encoding="utf-8")
        fixes = {
            "made_at_ms": 1,
            "looked": 2,
            "unchecked": 0,
            "auto": True,
            "fixes": [{"id": last, "before": "a", "after": "b", "terms": ["b"], "suggested": True}],
        }
        (made.live / "term-fixes.zh-TW.json").write_text(json.dumps(fixes), encoding="utf-8")
        made.engines.spoken = talk_words(5)

        kind, done = redo_to_end(made, 6000, 9000)

        project = made.project()
        report = json.loads((made.live / "term-fixes.zh-TW.json").read_text(encoding="utf-8"))

    moved = last + done["cues_after"]
    assert kind == "done"
    assert project["failed_cues"]["zh-TW"] == {"failed": [1, moved], "english": []}
    assert [f["id"] for f in report["fixes"]] == [moved]


def test_a_mixed_part_goes_in_pause_pieces_and_every_stretch_between_them_in_short_ones() -> None:
    pauses = [Chunk(2000, 5000), Chunk(5600, 9000), Chunk(25_000, 31_000)]

    chunks = redo_range.mixed_chunks(Chunk(0, 30_000), pauses)
    alone = redo_range.mixed_chunks(Chunk(1000, 21_000), [])

    assert chunks[:3] == [Chunk(0, 2000), Chunk(2000, 5600), Chunk(5600, 9000)]
    assert chunks[-1] == Chunk(25_000, 30_000)
    filled = chunks[3:-1]
    assert filled[0].start_ms == 9000 and filled[-1].end_ms == 25_000
    for found in (chunks, alone):
        assert all(b.start_ms <= a.end_ms for a, b in zip(found, found[1:], strict=False))
    assert all(c.duration_ms <= redo_range.FILL_MS for c in [*filled, *alone])
    assert (alone[0].start_ms, alone[-1].end_ms) == (1000, 21_000)


class MixedPauses(MixedTalk):
    """A ja+en talk whose voice detection finds one stretch of speech, 1 s to 3 s into the audio
    it is given."""

    def __init__(self) -> None:
        super().__init__()
        self.chunks: list[list[Chunk]] = []
        self.split_lengths: list[int] = []

    def resolve(self, options: JobOptions, folder: Path) -> tuple[Settings, Ports]:
        settings, ports = super().resolve(options, folder)
        return settings, replace(ports, split_vad=self._pauses)

    def _pauses(self, wav: Path) -> list[Chunk]:
        self.split_lengths.append(wav_duration_ms(wav))
        return [Chunk(1000, 3000)]

    def _transcribe(
        self,
        source: str,
        wav: Path,
        chunks: Sequence[Chunk],
        progress: Callable[[float], None],
        cancel: threading.Event,
    ) -> list[Word]:
        self.chunks.append(list(chunks))
        return super()._transcribe(source, wav, chunks, progress, cancel)


def test_a_mixed_part_reaches_the_engine_cut_at_its_pauses_with_nothing_left_out(
    tmp_path: Path,
) -> None:
    from test_mixed import mixed_words

    words = mixed_words()
    engines = MixedPauses()
    with studio(tmp_path, engines) as made:
        made.engines.spoken = [w for w in words if not 4500 <= w.start_ms < 9000]
        made.translate(source_lang="ja+en")
        engines.split_lengths.clear()
        made.engines.spoken = words

        kind, done = redo_to_end(made, 4600, 8900)

    sent = engines.chunks[-1]
    start, end = sent[0].start_ms, sent[-1].end_ms
    assert kind == "done", done
    assert (start, end) == (done["start_ms"] - 1000, done["end_ms"] + 1000)
    assert engines.split_lengths == [end - start]
    assert Chunk(start + 1000, start + 3000) in sent
    assert all(b.start_ms <= a.end_ms for a, b in zip(sent, sent[1:], strict=False))
    assert all(c.duration_ms <= redo_range.FILL_MS for c in sent)


def test_a_part_under_a_second_is_refused_as_too_short(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        made.engines.transcribed = 0

        short = plan(made, 6000, 6400)
        tried = made.client.post(
            f"/api/projects/{made.pid}/redo-range", json={"start_ms": 6000, "end_ms": 6400}
        )

    assert (short.status_code, codes(short)) == (422, ["redo.rangeShort"])
    assert "0:06.000" in short.json()["detail"] and "0:06.400" in short.json()["detail"]
    assert tried.status_code == 422
    assert made.engines.transcribed == 0


def test_a_backwards_part_under_a_second_shows_its_milliseconds() -> None:
    with pytest.raises(redo_range.BadRange) as raised:
        redo_range.check_range(5200, 5000, None)

    assert "0:05.200" in str(raised.value) and "0:05.000" in str(raised.value)


def test_a_part_claims_the_project_like_every_other_job(tmp_path: Path) -> None:
    with studio(tmp_path) as made:
        a_project_with_a_hole(made)
        made.engines.spoken = talk_words(5)
        restoring = made.beside("restore")
        restoring.mkdir()
        (restoring / "project.json").write_text("{}", encoding="utf-8")

        kind, _ = redo_to_end(made, 6000, 9000)

        backup = made.beside("previous")

    assert kind == "done"
    assert backup.is_dir() and not restoring.exists()
