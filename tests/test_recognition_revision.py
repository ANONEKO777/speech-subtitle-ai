"""A project records which revision of speech recognition made its words, the API says when that
is an older one until the person dismisses it, and the ledger makes every change to recognition
decide whether the revision rises."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest
from test_api import GUARD, Client, Rig, open_client
from test_pipeline import SETTINGS, Fakes

from backend.core import recognition
from backend.core.model import FormatError, Step
from backend.core.pipeline import PipelineError, run
from backend.core.subtitle_io import parse_project, read_text_file, render_project
from backend.main import AppConfig, create_app
from scripts.recognition_ledger import LEDGER, ROOT, accept, digest, main, problem, read_ledger


def stored(folder: Path) -> int:
    return parse_project(read_text_file(folder / "project.json")).recognition


def forget(folder: Path) -> None:
    """Make the project one that was recognized before revisions were recorded."""
    path = folder / "project.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    del record["recognition"]
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")


def newer_app(monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(recognition, "REVISION", recognition.REVISION + 1)
    return recognition.REVISION


@pytest.fixture
def video(tmp_path: Path) -> Path:
    path = tmp_path / "talk.mp4"
    path.write_bytes(b"video")
    return path


@contextmanager
def service(tmp_path: Path) -> Generator[Client]:
    with open_client(create_app(AppConfig(tmp_path / "data", GUARD, Rig().resolve))) as client:
        yield client


def translated(client: Client, video: Path) -> tuple[str, Path]:
    made = client.post("/api/projects", json={"video_path": str(video)}).json()
    folder = Path(made["folder"])
    run(video, folder, SETTINGS, Fakes().ports())
    return made["id"], folder


def standing(client: Client, pid: str) -> tuple[dict[str, object], bool]:
    """What the project says about its recognition, and whether the library points it out."""
    one = client.get(f"/api/projects/{pid}").json()["recognition"]
    [listed] = client.get("/api/projects").json()["projects"]
    return one, listed["older_recognition"]


def test_a_new_run_records_the_current_revision_and_is_not_pointed_out(
    tmp_path: Path, video: Path
) -> None:
    with service(tmp_path) as client:
        pid, folder = translated(client, video)

        said, pointed_out = standing(client, pid)

    now = recognition.REVISION
    assert stored(folder) == now
    assert said == {"revision": now, "current": now, "older": False, "dismissed": 0}
    assert pointed_out is False


def test_a_project_with_no_recorded_revision_is_older(tmp_path: Path, video: Path) -> None:
    with service(tmp_path) as client:
        pid, folder = translated(client, video)
        forget(folder)

        said, pointed_out = standing(client, pid)

    assert said == {"revision": 0, "current": recognition.REVISION, "older": True, "dismissed": 0}
    assert pointed_out is True


def test_a_project_file_without_a_revision_is_left_byte_for_byte(
    tmp_path: Path, video: Path
) -> None:
    folder = tmp_path / "p"
    run(video, folder, SETTINGS, Fakes().ports())
    forget(folder)
    before = (folder / "project.json").read_bytes()

    run(video, folder, SETTINGS, Fakes().ports())

    assert (folder / "project.json").read_bytes() == before
    golden = read_text_file(Path(__file__).parent / "golden" / "project.json")
    assert render_project(parse_project(golden)) == golden


def test_adding_a_language_keeps_the_revision_of_the_words(tmp_path: Path, video: Path) -> None:
    folder = tmp_path / "p"
    run(video, folder, SETTINGS, Fakes().ports())
    forget(folder)

    run(video, folder, replace(SETTINGS, target_lang="ko"), Fakes(mark="한").ports())

    assert stored(folder) == 0


def test_a_newer_revision_runs_nothing_by_itself(
    tmp_path: Path, video: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "p"
    run(video, folder, SETTINGS, Fakes().ports())
    first = recognition.REVISION
    newer_app(monkeypatch)

    report = run(video, folder, SETTINGS, Fakes().ports())

    assert report.ran == ()
    assert stored(folder) == first


def test_a_newer_revision_does_not_recognize_an_untranslated_talk_again(
    tmp_path: Path, video: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "p"
    with pytest.raises(PipelineError):
        run(video, folder, SETTINGS, Fakes(fail_translate_after=0).ports())
    first = recognition.REVISION
    newer_app(monkeypatch)

    report = run(video, folder, SETTINGS, Fakes().ports())

    assert report.ran == (Step.TRANSLATE, Step.EXPORT, Step.SUMMARIZE)
    assert stored(folder) == first


def test_words_made_again_take_the_new_revision_and_a_failed_try_does_not(
    tmp_path: Path, video: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "p"
    with pytest.raises(PipelineError):
        run(video, folder, SETTINGS, Fakes(fail_translate_after=0).ports())
    first = recognition.REVISION
    now = newer_app(monkeypatch)
    changed = replace(SETTINGS, asr_identity="whisper@2")

    with pytest.raises(PipelineError):
        run(video, folder, changed, Fakes(transcribe_error=OSError("gone")).ports())
    assert stored(folder) == first
    run(video, folder, changed, Fakes().ports())

    assert stored(folder) == now


@pytest.mark.parametrize("value", [-1, 1.5, "1", True, None])
def test_a_revision_that_is_no_count_is_refused(tmp_path: Path, video: Path, value: object) -> None:
    folder = tmp_path / "p"
    run(video, folder, SETTINGS, Fakes().ports())
    record = json.loads(read_text_file(folder / "project.json"))

    with pytest.raises(FormatError):
        parse_project(json.dumps({**record, "recognition": value}))


def test_dismissing_hides_the_notice_until_the_next_revision(
    tmp_path: Path, video: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with service(tmp_path) as client:
        pid, folder = translated(client, video)
        forget(folder)
        url = f"/api/projects/{pid}/playback"
        assert client.put(url, json={"dismiss_recognition": True}).status_code == 200
        client.put(url, json={"position_s": 5.0})
    first = recognition.REVISION

    with service(tmp_path) as restarted:
        said, pointed_out = standing(restarted, pid)
        assert (said["older"], said["dismissed"], pointed_out) == (True, first, False)

        now = newer_app(monkeypatch)
        said, pointed_out = standing(restarted, pid)

    assert (said["current"], said["dismissed"], pointed_out) == (now, first, True)


def test_watching_a_video_that_was_never_dismissed_writes_no_new_key(
    tmp_path: Path, video: Path
) -> None:
    with service(tmp_path) as client:
        pid, folder = translated(client, video)
        client.put(f"/api/projects/{pid}/playback", json={"position_s": 5.0})

    saved = json.loads((folder / "playback.json").read_text(encoding="utf-8"))

    assert sorted(saved) == ["duration_s", "offset_ms", "opened_at_ms", "position_s"]


def test_recognition_has_not_changed_without_a_decision_about_the_revision() -> None:
    said = problem(read_ledger(LEDGER), digest(ROOT), recognition.REVISION)

    assert said is None, said


ROWS = [
    {"revision": 1, "digest": "a", "why": "first", "date": "2026-12-08"},
    {"revision": 2, "digest": "b", "why": "new model", "date": "2026-12-09"},
]


@pytest.mark.parametrize(
    ("rows", "now", "revision", "holds"),
    [
        (ROWS, "b", 2, True),
        (ROWS, "c", 2, False),
        (ROWS, "b", 3, False),
        ([ROWS[1], ROWS[0]], "a", 1, False),
        ([], "a", 1, False),
    ],
    ids=["accepted", "changed", "raised-without-a-row", "revision-went-down", "empty"],
)
def test_the_ledger_holds_only_for_the_newest_accepted_state(
    rows: list[dict[str, object]], now: str, revision: int, holds: bool
) -> None:
    assert (problem(rows, now, revision) is None) is holds


def test_accepting_appends_one_row_and_only_once(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.json"
    shutil.copyfile(LEDGER, ledger)
    before = read_ledger(ledger)
    ledger.write_text(json.dumps(before[:-1] + [{**before[-1], "digest": "old"}]), "utf-8")

    assert main(["accept", "--why", "renamed a variable", "--ledger", str(ledger)]) == 0
    assert main(["accept", "--why", "again", "--ledger", str(ledger)]) == 0

    rows = read_ledger(ledger)
    assert len(rows) == len(before) + 1
    assert rows[-1]["why"] == "renamed a variable"
    assert rows[-1]["digest"] == digest(ROOT)
    assert problem(rows, digest(ROOT), recognition.REVISION) is None


def test_accepting_refuses_a_revision_lower_than_the_ledger_has(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps(ROWS), "utf-8")

    with pytest.raises(ValueError):
        accept(ledger, "back again", "c", 1)
    assert read_ledger(ledger) == ROWS


def edit(path: Path, change: Callable[[str], str]) -> None:
    text = path.read_text(encoding="utf-8")
    changed = change(text)
    assert changed != text
    path.write_text(changed, encoding="utf-8", newline="")


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """The parts of the repository the digest reads."""
    for folder in ("backend/core", "backend/engines", "tests/golden"):
        shutil.copytree(ROOT / folder, tmp_path / folder)
    registry = "backend/manager/registry.json"
    (tmp_path / registry).parent.mkdir(parents=True)
    shutil.copyfile(ROOT / registry, tmp_path / registry)
    return tmp_path


def first_asr_hash(root: Path) -> str:
    registry = json.loads((root / "backend/manager/registry.json").read_text(encoding="utf-8"))
    return next(m["sha256"] for m in registry["models"] if m["kind"] == "asr")


Edit = tuple[str, Callable[[str], str]]
OUTPUT_COULD_CHANGE: dict[str, Edit] = {
    "engine-code": ("backend/engines/whispercpp.py", lambda t: t + "\nEXTRA = 1\n"),
    "cue-code": ("backend/core/segmenter.py", lambda t: t + "\nEXTRA = 1\n"),
    "asr-step": (
        "backend/core/pipeline.py",
        lambda t: t.replace("if not words:", "if len(words) < 2:", 1),
    ),
    "cut-label": (
        "backend/core/pipeline.py",
        lambda t: t.replace('UNSPACED_CUT = "', 'UNSPACED_CUT = "x', 1),
    ),
    "golden-cues": ("tests/golden/en_15s/subs.en.json", lambda t: t.replace('"en": "', '"en": "x')),
}
OUTPUT_STAYS: dict[str, Edit] = {
    "comment": ("backend/core/segmenter.py", lambda t: t + "\n# a note\n"),
    "blank-lines": ("backend/core/vad.py", lambda t: t.replace("\ndef ", "\n\n\ndef ", 1)),
    "line-ends": ("tests/golden/en_15s/segments.json", lambda t: t.replace("\n", "\r\n")),
    "translate-step": (
        "backend/core/pipeline.py",
        lambda t: t.replace("building = draft if", "building = draft  if", 1),
    ),
}


@pytest.mark.parametrize(("name", "change"), OUTPUT_COULD_CHANGE.values(), ids=OUTPUT_COULD_CHANGE)
def test_the_digest_follows_what_could_change_the_words_or_cues(
    copy: Path, name: str, change: Callable[[str], str]
) -> None:
    assert digest(copy) == digest(ROOT)

    edit(copy / name, change)

    assert digest(copy) != digest(ROOT)


@pytest.mark.parametrize(("name", "change"), OUTPUT_STAYS.values(), ids=OUTPUT_STAYS)
def test_the_digest_ignores_what_cannot(
    copy: Path, name: str, change: Callable[[str], str]
) -> None:
    edit(copy / name, change)

    assert digest(copy) == digest(ROOT)


def test_the_digest_follows_a_shipped_speech_model(copy: Path) -> None:
    sha = first_asr_hash(copy)

    edit(copy / "backend/manager/registry.json", lambda t: t.replace(sha, "0" * len(sha)))

    assert digest(copy) != digest(ROOT)
