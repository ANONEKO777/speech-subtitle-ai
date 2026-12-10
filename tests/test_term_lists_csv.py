"""The CSV a term list is shared in: a cell never opens as a formula, a spelling may hold `|`,
a huge cell is a 422, and control characters are refused."""

from __future__ import annotations

import csv
import io
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_api import AUTH, GUARD

from backend.core import term_lists
from backend.core.jobs import JobOptions
from backend.core.pipeline import Ports, Settings
from backend.core.term_lists import TermEntry, TermList, TermListError
from backend.main import AppConfig, create_app


def _list(*entries: TermEntry, name: str = "Mine") -> TermList:
    return TermList("id", name, ("zh-TW",), entries)


def _entry(said: tuple[str, ...], zh: str = "", note: str = "") -> TermEntry:
    return TermEntry(said, {"zh-TW": zh} if zh else {}, note)


def _round_trip(lst: TermList) -> TermList:
    return term_lists.import_text(term_lists.export_csv(lst), lst.name)


def _cells(csv_text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(csv_text.removeprefix("\ufeff"))))


@pytest.mark.parametrize("start", ["=", "+", "-", "@"])
def test_a_cell_that_would_be_a_formula_is_written_with_a_leading_quote(start: str) -> None:
    lst = _list(_entry((f"{start}cmd|x",), f"{start}1+1", f"{start}note"))

    row = _cells(term_lists.export_csv(lst))[1]

    assert [cell[0] for cell in row] == ["'", "'", "'"]
    assert _round_trip(lst).entries == lst.entries


def test_the_quote_is_removed_on_import_and_a_term_that_starts_with_a_quote_survives() -> None:
    entries = (
        _entry(("'tis",), "'嗯", "'note"),
        _entry(("''=x",), "'=y", "'-z"),
        _entry(("it's",), "a'b", "n"),
    )
    lst = _list(*entries)

    exported = _cells(term_lists.export_csv(lst))

    assert exported[1][0] == "''tis"
    assert exported[2][0] == "'''=x"
    assert exported[3][0] == "it's"
    assert _round_trip(lst).entries == entries


def test_a_tab_or_return_at_the_start_of_a_cell_in_a_file_is_not_a_formula_after_import() -> None:
    made = term_lists.import_text('said,zh-TW,note\n"\tx",y,\n', "Mine")

    assert made.entries[0].said == ("x",)


def test_a_file_typed_in_a_spreadsheet_keeps_its_plain_quote() -> None:
    made = term_lists.import_text("said,zh-TW\n'tis,'嗯\n", "Mine")

    assert made.entries[0].said == ("'tis",)
    assert made.entries[0].wanted == {"zh-TW": "'嗯"}


def test_spellings_that_hold_a_bar_or_a_backslash_come_back_the_same() -> None:
    entries = (
        _entry(("a|b", "c"), "x|y"),
        _entry(("C:\\dir", "x\\|y", "end\\"), "p\\q"),
        _entry(("|", "||", "\\\\"), "z"),
    )
    lst = _list(*entries)

    again = _round_trip(lst)

    assert again.entries == entries
    assert _cells(term_lists.export_csv(lst))[1][0] == "a\\|b | c"


def test_a_file_with_plain_bar_separated_spellings_still_imports() -> None:
    made = term_lists.import_text("said,zh-TW\nカービィ | カビィ|Kirby,卡比\nC:\\dir,x\n", "Mine")

    assert made.entries[0].said == ("カービィ", "カビィ", "Kirby")
    assert made.entries[1].said == ("C:\\dir",)


def test_a_cell_over_the_csv_field_limit_is_a_term_list_error() -> None:
    huge = "x" * (csv.field_size_limit() + 1)

    with pytest.raises(TermListError, match="CSV"):
        term_lists.import_text(f"said,zh-TW\n{huge},y\n", "Mine")


@pytest.mark.parametrize(
    "text", ["a\x00b", "a\tb", "a\x1fb", "a\x7fb", "a\x85b", "a\ud800b"], ids=repr
)
def test_a_control_character_in_any_field_is_refused_with_its_reason(text: str) -> None:
    fields = {
        "name": {"name": text},
        "spelling": {"name": "n", "entries": [{"said": [text]}]},
        "translation": {"name": "n", "entries": [{"said": ["a"], "wanted": {"zh-TW": text}}]},
        "note": {"name": "n", "entries": [{"said": ["a"], "note": text}]},
    }
    for raw in fields.values():
        with pytest.raises(TermListError, match="control character"):
            TermList.parse(raw)


@pytest.mark.parametrize("char", ["\u00ad", "​", "‍", "‏", "‮", "⁦", "﻿"], ids=repr)
def test_a_zero_width_or_direction_character_in_a_term_is_refused(char: str) -> None:
    said = {"name": "n", "entries": [{"said": [f"King{char} Dedede"]}]}
    wanted = {"name": "n", "entries": [{"said": ["a"], "wanted": {"zh-TW": f"帝帝{char}帝大王"}}]}
    for raw in (said, wanted):
        with pytest.raises(TermListError, match=rf"invisible character \(U\+{ord(char):04X}\)"):
            TermList.parse(raw)
    with pytest.raises(TermListError, match="invisible character"):
        term_lists.import_text(f"said,zh-TW\na{char}b,c\n", "Mine")


def test_a_control_character_in_a_csv_cell_is_refused() -> None:
    with pytest.raises(TermListError, match=r"control character \(U\+0000\)"):
        term_lists.import_text("said,zh-TW\na,b\x00c\n", "Mine")
    with pytest.raises(TermListError, match=r"control character \(U\+0009\)"):
        term_lists.import_text('said,zh-TW\na,"b\tc"\n', "Mine")


def test_a_tab_around_a_value_is_trimmed_not_refused() -> None:
    made = TermList.parse({"name": "n", "entries": [{"said": ["\ta\t"]}]})

    assert made.entries[0].said == ("a",)


def _no_job(options: JobOptions, folder: Path) -> tuple[Settings, Ports]:
    raise AssertionError("no job runs here")


@pytest.fixture
def client(tmp_path: Path) -> Generator[Any]:
    app = create_app(AppConfig(tmp_path / "data", GUARD, _no_job))
    with TestClient(app, headers=AUTH) as c:
        yield c


def _refused(response: Any) -> str:
    assert response.status_code == 422, response.text
    notice = response.json()["notices"][0]
    assert notice["code"] == "terms.invalid"
    return str(response.text)


def test_the_api_exports_and_imports_a_hostile_list_unchanged(client: Any) -> None:
    entries = [
        {"said": ['=HYPERLINK("x")|y', "a|b", "'q"], "wanted": {"zh-TW": "+1|\\"}, "note": "-1"},
        {"said": ["@sum", "C:\\dir"], "wanted": {"zh-TW": "'x"}, "note": ""},
    ]
    made = client.post("/api/term-lists", json={"name": "Hostile", "entries": entries})
    assert made.status_code == 201, made.text
    list_id = made.json()["id"]

    csv_text = client.get(f"/api/term-lists/{list_id}/export?format=csv").text
    again = client.post("/api/term-lists/import", json={"text": csv_text, "name": "back"})

    assert again.status_code == 201, again.text
    assert again.json()["entries"] == made.json()["entries"]
    assert all(row[0][:1] not in "=+-@" for row in _cells(csv_text)[1:])


def test_the_api_answers_a_cell_over_the_field_limit_with_422_and_the_notice(client: Any) -> None:
    huge = "x" * (csv.field_size_limit() + 1)

    response = client.post(
        "/api/term-lists/import", json={"text": f"said,zh-TW\n{huge},y\n", "name": "Big"}
    )

    assert "CSV" in _refused(response)
    assert client.get("/api/term-lists").json() == {"lists": []}


@pytest.mark.parametrize("text", ["said,zh-TW\na,b\x00c\n", 'said,zh-TW\na,"b\tc"\n'])
def test_the_api_refuses_a_control_character_in_a_csv_with_the_notice(
    client: Any, text: str
) -> None:
    response = client.post("/api/term-lists/import", json={"text": text, "name": "Bad"})

    assert "control character" in _refused(response)
    assert client.get("/api/term-lists").json() == {"lists": []}


def test_the_api_refuses_a_control_character_in_json_and_in_a_new_list(client: Any) -> None:
    exported = '{"name": "n", "entries": [{"said": ["a\\u0000b"]}]}'

    imported = client.post("/api/term-lists/import", json={"text": exported, "name": "x"})
    created = client.post(
        "/api/term-lists", json={"name": "n", "entries": [{"said": ["a"], "note": "x\ty"}]}
    )

    assert "control character" in _refused(imported)
    assert "control character" in _refused(created)
    lone = client.post(
        "/api/term-lists/import", json={"text": exported.replace("\\u0000", "\\ud800"), "name": "x"}
    )
    assert "control character" in _refused(lone)
