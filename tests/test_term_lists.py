"""Term lists: the library, the lists a job turns on, what a translation request carries, and
correcting a finished translation with them."""

from __future__ import annotations

import json
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_api import AUTH, GUARD, events, make_project, start_job
from test_pipeline import SETTINGS, Fakes

from backend.core import term_fix, term_lists
from backend.core.jobs import JobOptions
from backend.core.languages import get
from backend.core.model import Cue
from backend.core.pipeline import LlmSession, Ports, Settings
from backend.core.source_langs import ENGLISH_SOURCE, get_source
from backend.core.term_lists import TermChoice, TermLibrary, TermList, TermListError
from backend.core.translate import (
    Batch,
    GlossaryEntry,
    Unit,
    build_request,
    clean_line,
    relevant,
)
from backend.llm.ask import ReplyError
from backend.llm.client import Message
from backend.main import AppConfig, create_app

ZH = get("zh-TW")
JA = get_source("ja").toward(ZH)


def _list(name: str, *rows: tuple[list[str], dict[str, str]], note: str = "") -> TermList:
    raw = {"name": name, "entries": [{"said": s, "wanted": w, "note": note} for s, w in rows]}
    return TermList.parse(raw)


KIRBY = _list("Kirby", (["デデデ大王", "デデデ"], {"zh-TW": "帝帝帝大王", "ja": "デデデ大王"}))
OTHER = _list(
    "Fan wiki", (["デデデ大王"], {"zh-TW": "迪迪迪大王"}), (["ワドルディ"], {"zh-TW": "瓦豆魯迪"})
)


def test_a_saved_list_reads_back_and_a_second_list_of_the_same_name_is_refused(
    tmp_path: Path,
) -> None:
    library = TermLibrary(tmp_path)
    library.save(KIRBY)
    library.save(OTHER)

    assert [lst.name for lst in TermLibrary(tmp_path).lists()] == ["Kirby", "Fan wiki"]
    assert TermLibrary(tmp_path).lists()[0] == KIRBY
    with pytest.raises(TermListError, match="already a list named"):
        library.save(replace(OTHER, id="new", name="KIRBY"))
    assert library.delete(KIRBY.id) and not library.delete(KIRBY.id)
    assert [lst.name for lst in library.lists()] == ["Fan wiki"]


def test_a_damaged_library_is_refused_and_never_written_over(tmp_path: Path) -> None:
    (tmp_path / term_lists.LIBRARY_FILE).write_text("{ broken", encoding="utf-8")
    library = TermLibrary(tmp_path)

    with pytest.raises(term_lists.LibraryUnreadable):
        library.save(KIRBY)
    assert (tmp_path / term_lists.LIBRARY_FILE).read_text(encoding="utf-8") == "{ broken"


def test_a_choice_gives_one_line_per_spelling_for_the_target_and_skips_other_languages() -> None:
    lines = term_lists.entries_for([KIRBY, OTHER], TermChoice((KIRBY.id,)), "zh-TW")

    assert lines == (
        GlossaryEntry("デデデ大王", "帝帝帝大王", listed=True),
        GlossaryEntry("デデデ", "帝帝帝大王", listed=True),
    )
    assert term_lists.entries_for([KIRBY], TermChoice((KIRBY.id,)), "ko") == ()
    assert term_lists.entries_for([KIRBY], TermChoice(("deleted",)), "zh-TW") == ()


def test_two_lists_that_differ_on_a_term_are_a_conflict_the_first_wins_until_one_is_picked() -> (
    None
):
    both = TermChoice((KIRBY.id, OTHER.id))
    [conflict] = term_lists.conflicts([KIRBY, OTHER], both, "zh-TW")

    assert conflict.options == ((KIRBY.id, "帝帝帝大王"), (OTHER.id, "迪迪迪大王"))
    assert conflict.chosen == KIRBY.id
    picked = TermChoice.parse({"lists": list(both.lists), "prefer": {"デデデ大王": OTHER.id}})
    lines = dict((e.term, e.zh) for e in term_lists.entries_for([KIRBY, OTHER], picked, "zh-TW"))
    assert lines == {"デデデ大王": "迪迪迪大王", "デデデ": "帝帝帝大王", "ワドルディ": "瓦豆魯迪"}


def test_a_list_goes_out_and_comes_back_as_csv_and_as_json() -> None:
    noted = _list("Kirby", (["デデデ大王", "デデデ"], {"zh-TW": "帝帝帝大王"}), note="a king")
    for text in (term_lists.export_csv(noted), term_lists.export_json(noted)):
        back = term_lists.import_text(text, "Kirby")
        assert (back.name, back.langs, back.entries) == ("Kirby", noted.langs, noted.entries)
        assert back.id != noted.id
    assert term_lists.import_text(term_lists.export_json(noted), "file name").name == "Kirby"


def test_a_spreadsheet_csv_with_a_wrong_header_or_language_is_refused_with_the_reason() -> None:
    made = term_lists.import_text("said,zh-TW,note\nカービィ | カビィ,卡比,\n\n", "Mine")
    assert made.entries[0].said == ("カービィ", "カビィ") and made.name == "Mine"
    with pytest.raises(TermListError, match='first column must be "said"'):
        term_lists.import_text("word,zh-TW\nカービィ,卡比\n", "Mine")
    with pytest.raises(TermListError, match="unknown target language"):
        term_lists.import_text("said,xx\nカービィ,卡比\n", "Mine")


def _cues(*rows: tuple[str, str]) -> list[Cue]:
    return [Cue(i, i * 2000, i * 2000 + 1500, src, zh, "ja") for i, (src, zh) in enumerate(rows)]


def test_a_request_carries_only_the_listed_terms_its_text_says_with_their_notes() -> None:
    cues = _cues(("デデデ大王が来た。", ""), ("カービィは強い。", ""))
    glossary = (
        GlossaryEntry("Perforce"),
        GlossaryEntry("デデデ大王", "帝帝帝大王", note="the king", listed=True),
        GlossaryEntry("ワドルディ", "瓦豆魯迪", listed=True),
    )
    request = build_request(cues, Batch((Unit(0, 1, True),)), glossary, 0, ZH, JA)
    system = request.messages[0]["content"]

    assert '"デデデ大王" must be translated as "帝帝帝大王" (the king)' in system
    assert "Perforce" in system
    assert "ワドルディ" not in system


def test_a_run_without_term_lists_keeps_its_cache_key() -> None:
    from backend.core.pipeline import STEPS, derive_key

    translate = next(spec for spec in STEPS if spec.step.value == "translate")
    upstream = {need: "x" for need in translate.needs}
    plain = derive_key(translate, SETTINGS, "v", upstream)
    listed = replace(
        SETTINGS, glossary=(*SETTINGS.glossary, GlossaryEntry("talk", "對談", listed=True))
    )

    assert [e.key() for e in SETTINGS.glossary] == [
        {"term": e.term, "zh": e.zh} for e in SETTINGS.glossary
    ]
    assert derive_key(translate, listed, "v", upstream) != plain


def test_a_listed_translation_wins_over_a_taiwan_wording_rewrite() -> None:
    src = "ビデオナンバーを見て。"
    plain = clean_line(ZH, "請看視頻號。", src, JA, ())
    kept = clean_line(
        ZH, "請看視頻號。", src, JA, (GlossaryEntry("ビデオナンバー", "視頻號", listed=True),)
    )

    assert "視頻號" not in plain
    assert kept == "請看視頻號。"


KING = (
    GlossaryEntry("デデデ大王", "帝帝帝大王", listed=True),
    GlossaryEntry("ワドルディ", "瓦豆魯迪", listed=True),
)


def test_a_line_is_looked_at_when_its_source_says_a_term_or_its_translation_nearly_has_it() -> None:
    said, near, right, other, once_of_two = _cues(
        ("デデデ大王が来た。", "德德大王來了。"),
        ("あの王様が来た。", "帝帝大王來了。"),
        ("デデデ大王が来た。", "帝帝帝大王來了。"),
        ("カービィは強い。", "卡比很強。"),
        ("デデデ大王が来た。デデデ大王は笑った。", "德德大王來了。帝帝帝大王笑了。"),
    )

    assert term_fix.suspects(said, KING) == (KING[0],)
    assert term_fix.suspects(near, KING) == (KING[0],)
    assert term_fix.suspects(right, KING) == ()
    assert term_fix.suspects(other, KING) == ()
    assert term_fix.suspects(once_of_two, KING) == (KING[0],)


def test_a_line_is_looked_at_when_speech_recognition_misspelled_the_term() -> None:
    king = (GlossaryEntry("King Dedede", "帝帝帝大王", listed=True),)
    dee = (GlossaryEntry("Dee", "迪", listed=True),)
    misheard, all_right, short = _cues(
        ("meets king dedeat at the gate of his\ncastle king dedeat is not a villain", "遇見德德大王，在他城堡的門前，帝帝帝大王不是反派"),
        ("meets king dedeat at the gate of his\ncastle king dedeat is not a villain", "遇見帝帝帝大王，在他城堡的門前，帝帝帝大王不是反派"),
        ("we went deep into the den", "我們深入巢穴"),
    )

    assert term_fix.suspects(misheard, king) == king
    assert term_fix.suspects(all_right, king) == ()
    assert term_fix.suspects(short, dee) == ()


def test_a_term_broken_over_two_lines_of_a_cue_is_still_said() -> None:
    king = GlossaryEntry("King Dedede", "帝帝帝大王", listed=True)
    kana = GlossaryEntry("デデデ大王", "帝帝帝大王", listed=True)

    assert king.said_times("we meet King\nDedede today") == 1
    assert kana.said_times("デデデ\n大王が来た") == 1
    assert relevant((king,), "at the gate King\nDedede waits") == (king,)


def _fixer(*answers: dict[int, str] | str) -> tuple[list[str], Any]:
    asked: list[str] = []
    replies = list(answers)

    def chat(messages: Sequence[Message], temperature: float) -> str:
        asked.append("\n".join(message["content"] for message in messages))
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, str):
            return reply
        lines = [{"id": i, "text": text} for i, text in reply.items()]
        return json.dumps({"lines": lines}, ensure_ascii=False)

    return asked, chat


def test_the_model_fixes_only_the_term_and_a_rewrite_of_the_whole_line_is_not_kept() -> None:
    cues = _cues(
        ("デデデ大王が来た。", "德德大王來了。"),
        ("ワドルディが走る。", "瓦多迪在跑。"),
        ("デデデ大王は怒った。", "德德大王生氣了。"),
    )
    asked, chat = _fixer(
        {0: "帝帝帝大王來了。", 1: "瓦豆魯迪今天在公園裡快樂地跑來跑去。", 2: "德德大王生氣了。"}
    )

    report = term_fix.correct(cues, KING, chat, ZH, JA, sleep=lambda s: None)

    assert [(f.cue_id, f.before, f.after, f.terms) for f in report.fixes] == [
        (0, "德德大王來了。", "帝帝帝大王來了。", ("帝帝帝大王",))
    ]
    assert (report.looked, report.unchecked) == (3, 0)
    assert len(asked) == 1 and '"デデデ大王" must be translated as "帝帝帝大王"' in asked[0]


def test_a_line_with_one_right_and_one_wrong_mention_is_fixed() -> None:
    cues = _cues(("デデデ大王が来た。デデデ大王は笑った。", "德德大王來了。帝帝帝大王笑了。"))
    asked, chat = _fixer({0: "帝帝帝大王來了。帝帝帝大王笑了。"})

    report = term_fix.correct(cues, KING, chat, ZH, JA, sleep=lambda s: None)

    assert [f.after for f in report.fixes] == ["帝帝帝大王來了。帝帝帝大王笑了。"]
    assert 'mentions \\"デデデ大王\\" 2 time(s), but the translation writes \\"帝帝帝大王\\" only 1' in asked[0]


def test_replies_that_stay_broken_leave_the_lines_as_they_were_and_are_counted() -> None:
    cues = _cues(("デデデ大王が来た。", "德德大王來了。"))
    _, chat = _fixer("not json")

    report = term_fix.correct(cues, KING, chat, ZH, JA, sleep=lambda s: None, retries=1)

    assert report.fixes == () and (report.looked, report.unchecked) == (1, 1)


def test_a_fix_that_fails_the_translate_checks_is_asked_again() -> None:
    cues = _cues(("デデデ大王が来た。", "德德大王來了。"))
    _, chat = _fixer({0: "帝帝帝大王が来た。"}, {0: "帝帝帝大王來了。"})

    report = term_fix.correct(cues, KING, chat, ZH, JA, sleep=lambda s: None)

    assert [f.after for f in report.fixes] == ["帝帝帝大王來了。"]


def test_a_reply_missing_a_line_is_rejected() -> None:
    cues = _cues(("デデデ大王が来た。", "德德大王來了。"), ("デデデ大王だ。", "德德大王。"))
    batch = [(0, KING[:1]), (1, KING[:1])]
    with pytest.raises(ReplyError, match="missing ids"):
        term_fix._parse(  # pyright: ignore[reportPrivateUsage]
            json.dumps({"lines": [{"id": 0, "text": "帝帝帝大王來了。"}]}),
            batch,
            cues,
            ZH,
            JA,
            KING,
        )


class FixRig(Fakes):
    """The pipeline's fakes, whose model also answers a term check by adding the wanted term."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: list[JobOptions] = []
        self.wanted = ""

    def resolve(self, options: JobOptions, folder: Path) -> tuple[Settings, Ports]:
        self.seen.append(options)
        return SETTINGS, self.ports()

    @contextmanager
    def open_llm(self, cancel: Any) -> Generator[LlmSession]:
        def chat(messages: Sequence[Message], temperature: float) -> str:
            body = json.loads(messages[1]["content"])
            if "lines" not in body:
                return self.translate(messages, temperature)
            lines = [
                {"id": ln["id"], "text": ln["translation"] + self.wanted} for ln in body["lines"]
            ]
            return json.dumps({"lines": lines}, ensure_ascii=False)

        yield LlmSession(chat, self.summarize)


@pytest.fixture
def fix_rig() -> FixRig:
    return FixRig()


@pytest.fixture
def client(tmp_path: Path, fix_rig: FixRig) -> Generator[Any]:
    app = create_app(AppConfig(tmp_path / "data", GUARD, fix_rig.resolve))
    with TestClient(app, headers=AUTH) as c:
        yield c


@pytest.fixture
def video(tmp_path: Path) -> Path:
    path = tmp_path / "talk.mp4"
    path.write_bytes(b"not a real video")
    return path


def _make_list(client: Any, name: str, said: str, zh: str) -> str:
    body = {"name": name, "entries": [{"said": [said], "wanted": {"zh-TW": zh}}]}
    response = client.post("/api/term-lists", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_the_library_routes_keep_lists_and_refuse_a_bad_one_with_a_notice(client: Any) -> None:
    list_id = _make_list(client, "Kirby", "デデデ大王", "帝帝帝大王")
    bad = client.post("/api/term-lists", json={"name": "Empty", "entries": [{"said": []}]})
    renamed = client.put(f"/api/term-lists/{list_id}", json={"name": "Kirby 2", "entries": []})

    assert bad.status_code == 422 and bad.json()["notices"][0]["code"] == "terms.invalid"
    assert renamed.json()["name"] == "Kirby 2"
    assert [lst["name"] for lst in client.get("/api/term-lists").json()["lists"]] == ["Kirby 2"]
    exported = client.get(f"/api/term-lists/{list_id}/export?format=json").text
    again = client.post("/api/term-lists/import", json={"text": exported, "name": "x"})
    assert again.status_code == 201 and again.json()["name"] == "Kirby 2 (2)"
    assert client.delete(f"/api/term-lists/{list_id}").status_code == 200
    assert client.delete(f"/api/term-lists/{list_id}").status_code == 404


def test_a_job_turns_lists_on_and_the_project_remembers_them_for_the_next_job(
    client: Any, video: Path, fix_rig: FixRig
) -> None:
    pid = make_project(client, video)
    list_id = _make_list(client, "Kirby", "デデデ大王", "帝帝帝大王")
    job = start_job(client, pid, term_lists={"lists": [list_id]})
    events(client, job["id"])
    again = start_job(client, pid)
    events(client, again["id"])

    assert [o.terms for o in fix_rig.seen] == [TermChoice((list_id,))] * 2
    assert client.get(f"/api/projects/{pid}/term-lists").json()["lists"] == [list_id]
    conflicts = client.post(
        "/api/term-lists/conflicts",
        json={"term_lists": {"lists": [list_id]}, "target_lang": "zh-TW"},
    )
    assert conflicts.json() == {"conflicts": []}


def test_correcting_saves_hand_edits_lists_them_and_undo_puts_the_line_back(
    client: Any, video: Path, fix_rig: FixRig
) -> None:
    pid = make_project(client, video)
    events(client, start_job(client, pid)["id"])
    cues = client.get(f"/api/projects/{pid}/subtitles?lang=bilingual&format=json").json()["cues"]
    said = cues[0]["en"].split()[0]
    refused = client.post(f"/api/projects/{pid}/term-fix", json={})
    assert refused.json()["notices"][0]["code"] == "terms.noneOn"
    list_id = _make_list(client, "Talk", said, "詞彙")
    client.put(f"/api/projects/{pid}/term-lists", json={"lists": [list_id]})
    fix_rig.wanted = "詞彙"

    job = client.post(f"/api/projects/{pid}/term-fix", json={"target_lang": "zh-TW"})
    assert job.status_code == 202 and job.json()["kind"] == "term_fix"
    assert events(client, job.json()["id"])[-1][0] == "done"
    report = client.get(f"/api/projects/{pid}/term-fix").json()["report"]
    fixed = [f for f in report["fixes"] if f["id"] == cues[0]["id"]]

    assert fixed and fixed[0]["after"] == cues[0]["zh"] + "詞彙" and fixed[0]["state"] == "applied"
    assert cues[0]["id"] in client.get(f"/api/projects/{pid}/edits").json()["ids"]
    undone = client.post(f"/api/projects/{pid}/term-fix/undo", json={"ids": [cues[0]["id"]]})
    assert [f["state"] for f in undone.json()["report"]["fixes"] if f["id"] == cues[0]["id"]] == [
        "undone"
    ]
    assert cues[0]["id"] not in client.get(f"/api/projects/{pid}/edits").json()["ids"]
    client.post(f"/api/projects/{pid}/term-fix/redo", json={"ids": [cues[0]["id"]]})
    assert cues[0]["id"] in client.get(f"/api/projects/{pid}/edits").json()["ids"]
    client.delete(f"/api/projects/{pid}/term-fix")
    assert client.get(f"/api/projects/{pid}/term-fix").json() == {"report": None}
    assert cues[0]["id"] in client.get(f"/api/projects/{pid}/edits").json()["ids"]


def test_english_source_spelling_is_matched_as_a_whole_word() -> None:
    entry = GlossaryEntry("AI", "人工智慧", listed=True)
    assert entry.said_in("we use AI here") and not entry.said_in("they said so")
    assert ENGLISH_SOURCE.code == "en"


def test_the_app_resolver_gives_the_lists_the_project_remembers_when_a_job_names_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.main import default_resolver
    from backend.manager import resolve as resolve_module

    data, folder = tmp_path / "data", tmp_path / "project"
    folder.mkdir()
    TermLibrary(data).save(KIRBY)
    term_lists.write_choice(folder, TermChoice((KIRBY.id,)))
    seen: list[tuple[GlossaryEntry, ...]] = []

    def resolve(request: resolve_module.Request, folder: Path) -> tuple[Settings, None]:
        seen.append(request.glossary)
        return SETTINGS, None

    monkeypatch.setattr(resolve_module, "resolve", resolve)
    options = JobOptions("whispercpp", "q", None, True, False, 8, "zh-TW", "ja")

    default_resolver(data)(options, folder)
    default_resolver(data)(replace(options, terms=TermChoice()), folder)

    assert [e.zh for e in seen[0]] == ["帝帝帝大王", "帝帝帝大王"] and seen[1] == ()


def test_the_lists_a_video_has_on_stay_with_it_when_new_recognition_is_swapped_in(
    tmp_path: Path,
) -> None:
    from backend.core import project_folders

    live = tmp_path / "0123456789abcdef"
    live.mkdir()
    (live / "project.json").write_text("{}", encoding="utf-8")
    term_lists.write_choice(live, TermChoice((KIRBY.id,)))
    folders = project_folders.Folders(live)
    folders.ready.mkdir()
    (folders.ready / "project.json").write_text("{}", encoding="utf-8")

    project_folders.swap_in(folders)

    assert term_lists.read_choice(live) == TermChoice((KIRBY.id,))
