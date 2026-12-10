"""Term lists: named lists of terms the person keeps, each with the translation it wants in each
subtitle language. A translation turns on none, one or several of them (`TermChoice`). The model
then gets the entries of the lists that are on, as glossary lines, and "correct with term lists"
fixes the lines that got a listed term wrong (`term_fix`).

The library is one file in the app data, `term-lists.json`. A project keeps the lists its last
translation used in `term-choice.json`, so adding a language or correcting uses them again.
"""

from __future__ import annotations

import csv
import io
import json
import threading
import unicodedata
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from backend.core.jsontext import parse_json
from backend.core.languages import get as get_language
from backend.core.subtitle_io import read_text_file, write_text_file
from backend.core.translate import GlossaryEntry

LIBRARY_FILE = "term-lists.json"
CHOICE_FILE = "term-choice.json"
LIBRARY_SCHEMA = 1
EXPORT_FORMAT = "yimu-term-list"
SAID_SEPARATOR = "|"
"""Between the spellings of one term in a CSV cell. A `|` or a backslash inside a spelling gets
a backslash before it, so the term comes back as it was."""
FORMULA_STARTS = "=+-@\t\r"
"""A spreadsheet reads a cell that starts with one of these as a formula."""
CELL_QUOTE = "'"

MAX_NAME = 100
MAX_TEXT = 200
MAX_NOTE = 500
MAX_ENTRIES = 5000
MAX_LISTS = 200
_INVISIBLE = frozenset("\u00ad᠎​‌‍‎‏‪‫‬‭‮⁠⁡⁢⁣⁤⁦⁧⁨⁩﻿")
"""Zero-width and text-direction characters: a term with one would look like another term and
match nothing, or reorder the line it is written into."""


class TermListError(ValueError):
    """A list, an entry or an imported file that cannot be used, with the reason."""


class LibraryUnreadable(RuntimeError):
    """The library file exists and cannot be read. Nothing is written over it."""


def term_key(text: str) -> str:
    """How two spellings of a term are told apart: not by width or case."""
    return unicodedata.normalize("NFKC", text).casefold().strip()


def _line(name: str, text: object, limit: int, *, required: bool = True) -> str:
    if not isinstance(text, str):
        raise TermListError(f"{name} must be text")
    text = text.strip()
    if required and not text:
        raise TermListError(f"{name} is empty")
    if "\n" in text or "\r" in text:
        raise TermListError(f"{name} must be one line: {text!r}")
    for char in text:
        if unicodedata.category(char) in ("Cc", "Cs"):
            raise TermListError(
                f"{name} has a control character (U+{ord(char):04X}): {text[:40]!r}"
            )
        if char in _INVISIBLE:
            raise TermListError(
                f"{name} has an invisible character (U+{ord(char):04X}): {text[:40]!r}"
            )
    if len(text) > limit:
        raise TermListError(f"{name} is longer than {limit} characters: {text[:40]!r}")
    return text


def _lang(code: object) -> str:
    if not isinstance(code, str):
        raise TermListError("a language code must be text")
    try:
        return get_language(code).code
    except ValueError as exc:
        raise TermListError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class TermEntry:
    """One term: the ways the talk says or the recogniser writes it, the translation wanted in
    each subtitle language, and a note for the model. A language with no translation leaves the
    term to the model in that language."""

    said: tuple[str, ...]
    wanted: Mapping[str, str]
    note: str = ""

    @staticmethod
    def parse(raw: object) -> TermEntry:
        if not isinstance(raw, dict):
            raise TermListError("an entry must be an object")
        doc = cast("dict[str, Any]", raw)
        said_raw = doc.get("said")
        if not isinstance(said_raw, list) or not said_raw:
            raise TermListError("an entry needs at least one spelling of the term")
        said: list[str] = []
        for text in cast("list[object]", said_raw):
            spelling = _line("a spelling of the term", text, MAX_TEXT)
            if term_key(spelling) not in {term_key(s) for s in said}:
                said.append(spelling)
        wanted_raw = doc.get("wanted", {})
        if not isinstance(wanted_raw, dict):
            raise TermListError("the translations of an entry must be an object")
        wanted = {
            _lang(code): text
            for code, value in cast("dict[str, object]", wanted_raw).items()
            if (text := _line(f"the {code} translation", value, MAX_TEXT, required=False))
        }
        note = _line("the note", doc.get("note", ""), MAX_NOTE, required=False)
        return TermEntry(tuple(said), wanted, note)

    def to_json(self) -> dict[str, Any]:
        return {"said": list(self.said), "wanted": dict(self.wanted), "note": self.note}


@dataclass(frozen=True, slots=True)
class TermList:
    id: str
    name: str
    langs: tuple[str, ...]
    """The subtitle languages the list has a column for, in the order shown."""
    entries: tuple[TermEntry, ...]

    @staticmethod
    def parse(raw: object, list_id: str | None = None) -> TermList:
        """A list from JSON. `list_id` replaces the id in `raw`, which a new list has none of."""
        if not isinstance(raw, dict):
            raise TermListError("a term list must be an object")
        doc = cast("dict[str, Any]", raw)
        name = _line("the name of the list", doc.get("name"), MAX_NAME)
        langs_raw = doc.get("langs", [])
        if not isinstance(langs_raw, list):
            raise TermListError("the languages of a list must be a list")
        langs = list(dict.fromkeys(_lang(code) for code in cast("list[object]", langs_raw)))
        entries_raw = doc.get("entries", [])
        if not isinstance(entries_raw, list):
            raise TermListError("the entries of a list must be a list")
        entries = cast("list[object]", entries_raw)
        if len(entries) > MAX_ENTRIES:
            raise TermListError(f"a list holds at most {MAX_ENTRIES} entries")
        parsed = tuple(TermEntry.parse(entry) for entry in entries)
        for entry in parsed:
            langs.extend(code for code in entry.wanted if code not in langs)
        given = list_id or doc.get("id")
        if not isinstance(given, str) or not given:
            given = uuid.uuid4().hex
        return TermList(given, name, tuple(langs), parsed)

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "langs": list(self.langs),
            "entries": [entry.to_json() for entry in self.entries],
        }


@dataclass(frozen=True, slots=True)
class TermChoice:
    """The lists a translation uses, in order, and for a term that two of them translate
    differently, the list the person picked. A term nobody picked follows the first list."""

    lists: tuple[str, ...] = ()
    prefer: tuple[tuple[str, str], ...] = ()
    """(term key, list id) pairs."""

    @staticmethod
    def parse(raw: object) -> TermChoice:
        if raw is None:
            return TermChoice()
        if not isinstance(raw, dict):
            raise TermListError("a choice of term lists must be an object")
        doc = cast("dict[str, Any]", raw)
        lists = doc.get("lists", [])
        prefer = doc.get("prefer", {})
        if not isinstance(lists, list) or not all(
            isinstance(i, str) for i in cast("list[object]", lists)
        ):
            raise TermListError("lists must be a list of list ids")
        if not isinstance(prefer, dict) or not all(
            isinstance(v, str) for v in cast("dict[str, object]", prefer).values()
        ):
            raise TermListError("prefer must map a term to a list id")
        ids = tuple(dict.fromkeys(cast("list[str]", lists)))
        picks = cast("dict[str, str]", prefer)
        return TermChoice(
            ids, tuple(sorted((term_key(k), v) for k, v in picks.items() if v in ids))
        )

    def to_json(self) -> dict[str, Any]:
        return {"lists": list(self.lists), "prefer": dict(self.prefer)}

    def __bool__(self) -> bool:
        return bool(self.lists)


NO_TERMS = TermChoice()


@dataclass(frozen=True, slots=True)
class Conflict:
    """A term that two lists that are on translate differently into the same language."""

    key: str
    term: str
    options: tuple[tuple[str, str], ...]
    """(list id, translation) for each list that has the term, in the order of the choice."""
    chosen: str
    """The list whose translation is used now."""


@dataclass(frozen=True, slots=True)
class _Found:
    term: str
    list_id: str
    entry: TermEntry
    text: str


def _found(lists: Sequence[TermList], choice: TermChoice, target: str) -> dict[str, list[_Found]]:
    by_id = {lst.id: lst for lst in lists}
    found: dict[str, list[_Found]] = {}
    for list_id in choice.lists:
        lst = by_id.get(list_id)
        if lst is None:
            continue
        for entry in lst.entries:
            text = entry.wanted.get(target, "")
            if not text:
                continue
            for spelling in entry.said:
                seen = found.setdefault(term_key(spelling), [])
                if all(f.list_id != list_id for f in seen):
                    seen.append(_Found(spelling, list_id, entry, text))
    return found


def _chosen(key: str, options: list[_Found], choice: TermChoice) -> _Found:
    picked = dict(choice.prefer).get(key)
    return next((f for f in options if f.list_id == picked), options[0])


def conflicts(lists: Sequence[TermList], choice: TermChoice, target: str) -> list[Conflict]:
    """Every term the lists that are on translate into `target` in more than one way."""
    out: list[Conflict] = []
    for key, options in _found(lists, choice, target).items():
        if len({f.text for f in options}) < 2:
            continue
        out.append(
            Conflict(
                key,
                options[0].term,
                tuple((f.list_id, f.text) for f in options),
                _chosen(key, options, choice).list_id,
            )
        )
    return out


def entries_for(
    lists: Sequence[TermList], choice: TermChoice, target: str
) -> tuple[GlossaryEntry, ...]:
    """The glossary lines the lists that are on give a translation into `target`: one per
    spelling, from the picked list where two lists differ, else from the first. They are
    `listed`, so a request carries only those its text says."""
    return tuple(
        GlossaryEntry(f.term, f.text, note=f.entry.note, listed=True)
        for key, options in _found(lists, choice, target).items()
        for f in (_chosen(key, options, choice),)
    )


class TermLibrary:
    """The lists in `<user data>/term-lists.json`. Reads and writes are serialised."""

    def __init__(self, user_data: Path) -> None:
        self.path = user_data / LIBRARY_FILE
        self._lock = threading.Lock()

    def _read(self) -> list[TermList]:
        if not self.path.is_file():
            return []
        try:
            doc = parse_json(read_text_file(self.path))
            if not isinstance(doc, dict):
                raise TermListError("the library must be an object")
            raw = cast("dict[str, Any]", doc).get("lists", [])
            if not isinstance(raw, list):
                raise TermListError("lists must be a list")
            return [TermList.parse(item) for item in cast("list[object]", raw)]
        except (ValueError, OSError) as exc:
            raise LibraryUnreadable(f"{self.path}: {exc}") from exc

    def _write(self, lists: Iterable[TermList]) -> None:
        doc = {"schema_version": LIBRARY_SCHEMA, "lists": [lst.to_json() for lst in lists]}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_text_file(self.path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n")

    def lists(self) -> list[TermList]:
        with self._lock:
            return self._read()

    def save(self, lst: TermList) -> TermList:
        """Put `lst` in place of the list with its id, or add it at the end."""
        with self._lock:
            lists = self._read()
            names = {term_key(other.name) for other in lists if other.id != lst.id}
            if term_key(lst.name) in names:
                raise TermListError(f"there is already a list named {lst.name!r}")
            at = next((i for i, other in enumerate(lists) if other.id == lst.id), None)
            if at is None:
                if len(lists) >= MAX_LISTS:
                    raise TermListError(f"the library holds at most {MAX_LISTS} lists")
                lists.append(lst)
            else:
                lists[at] = lst
            self._write(lists)
            return lst

    def delete(self, list_id: str) -> bool:
        with self._lock:
            lists = self._read()
            kept = [lst for lst in lists if lst.id != list_id]
            if len(kept) == len(lists):
                return False
            self._write(kept)
            return True

    def entries_for(self, choice: TermChoice, target: str) -> tuple[GlossaryEntry, ...]:
        return entries_for(self.lists(), choice, target) if choice else ()


def read_choice(folder: Path) -> TermChoice:
    """The lists the project's last translation used, or none when the file is missing or
    damaged."""
    path = folder / CHOICE_FILE
    if not path.is_file():
        return NO_TERMS
    try:
        return TermChoice.parse(parse_json(read_text_file(path)))
    except (ValueError, OSError):
        return NO_TERMS


def write_choice(folder: Path, choice: TermChoice) -> None:
    path = folder / CHOICE_FILE
    if not choice:
        path.unlink(missing_ok=True)
        return
    write_text_file(path, json.dumps(choice.to_json(), ensure_ascii=False) + "\n")


def for_job(folder: Path, asked: TermChoice | None) -> TermChoice:
    """The lists a job on the project in `folder` uses: the ones asked for, which the project
    then remembers, else the ones it remembers."""
    if asked is None:
        return read_choice(folder)
    write_choice(folder, asked)
    return asked


def export_json(lst: TermList) -> str:
    doc = {
        "format": EXPORT_FORMAT,
        "version": LIBRARY_SCHEMA,
        "name": lst.name,
        "langs": list(lst.langs),
        "entries": [entry.to_json() for entry in lst.entries],
    }
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def _cell_out(text: str) -> str:
    """A cell a spreadsheet shows as text: a leading quote stops a formula, and a text that starts
    with a quote gets a second one, so `_cell_in` takes exactly one off."""
    return CELL_QUOTE + text if text[:1] in FORMULA_STARTS + CELL_QUOTE and text else text


def _cell_in(cell: str) -> str:
    """The text of a cell `_cell_out` wrote. A lone quote before an ordinary letter stays, as in
    a file somebody typed."""
    cell = cell.strip()
    if cell[:1] == CELL_QUOTE and cell[1:2] and cell[1] in FORMULA_STARTS + CELL_QUOTE:
        return cell[1:]
    return cell


def _said_out(said: Iterable[str]) -> str:
    escaped = (s.replace("\\", "\\\\").replace(SAID_SEPARATOR, "\\" + SAID_SEPARATOR) for s in said)
    return f" {SAID_SEPARATOR} ".join(escaped)


def _said_in(cell: str) -> list[str]:
    spellings: list[str] = []
    current: list[str] = []
    chars = iter(cell)
    for char in chars:
        if char == "\\":
            following = next(chars, "")
            if following in ("\\", SAID_SEPARATOR):
                current.append(following)
            else:
                current.append(char + following)
        elif char == SAID_SEPARATOR:
            spellings.append("".join(current))
            current = []
        else:
            current.append(char)
    spellings.append("".join(current))
    return [s.strip() for s in spellings if s.strip()]


def export_csv(lst: TermList) -> str:
    """A spreadsheet opens it: a byte order mark, then a header `said,<language codes>,note`.
    The spellings of a term share one cell, separated by `|`. A cell that would open as a formula
    gets a leading quote."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(["said", *lst.langs, "note"])
    for entry in lst.entries:
        writer.writerow(
            _cell_out(cell)
            for cell in (
                _said_out(entry.said),
                *(entry.wanted.get(code, "") for code in lst.langs),
                entry.note,
            )
        )
    return "﻿" + out.getvalue()


def _from_csv(text: str, name: str) -> dict[str, Any]:
    try:
        rows = [row for row in csv.reader(io.StringIO(text)) if any(cell.strip() for cell in row)]
    except csv.Error as exc:
        raise TermListError(f"the file is not a readable CSV: {exc}") from exc
    if not rows:
        raise TermListError("the file has no rows")
    header = [cell.strip() for cell in rows[0]]
    if not header or header[0].casefold() not in ("said", "term"):
        raise TermListError('the first column must be "said", the term as the talk says it')
    langs: list[str] = []
    note_at: int | None = None
    for at, cell in enumerate(header[1:], start=1):
        if cell.casefold() == "note":
            note_at = at
        elif cell:
            langs.append(_lang(cell))
    entries: list[dict[str, Any]] = []
    for row in rows[1:]:
        cells = [*row, *[""] * (len(header) - len(row))]
        said = _said_in(_cell_in(cells[0]))
        if not said:
            continue
        wanted = {
            code: _cell_in(cells[at])
            for at, code in enumerate(header[1:], start=1)
            if at != note_at and code
            for code in (_lang(code),)
        }
        note = _cell_in(cells[note_at]) if note_at is not None else ""
        entries.append({"said": said, "wanted": wanted, "note": note})
    return {"name": name, "langs": langs, "entries": entries}


def import_text(text: str, name: str) -> TermList:
    """A new list from a file `export_json` or `export_csv` wrote, or one a person made in a
    spreadsheet. `name` names a CSV list, and a JSON list without one."""
    text = text.removeprefix("﻿")
    if text.lstrip().startswith("{"):
        try:
            doc = parse_json(text)
        except ValueError as exc:
            raise TermListError(f"the file is not valid JSON: {exc}") from exc
        if not isinstance(doc, dict):
            raise TermListError("the file must hold one term list")
        raw = dict(cast("dict[str, Any]", doc))
        raw.setdefault("name", name)
        raw.pop("id", None)
    else:
        raw = _from_csv(text, name)
    return TermList.parse(raw, uuid.uuid4().hex)
