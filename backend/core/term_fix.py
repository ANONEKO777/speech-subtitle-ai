"""Correct with term lists: a finished translation gets the listed terms right.

The lists are the authority. A stretch of a translated line that looks like a listed
translation and is none (德德大王 where the list wants 帝帝帝大王) is a miss (`term_miss`). The
model is told which stretch to replace with which term, and its line is kept only when that is
all it changed, give or take a word of grammar next to the term; otherwise the stretch is
replaced as it stands.

The model also reads, by its own judgement, the lines whose talk says a listed term (or what
speech recognition made of it, Waldo D for Waddle Dee) more often than the translation has the
term. Such a change is kept only when it writes the listed term where the talk says it and
changes nothing away from it.

Both run after every translation with term lists on, and when the person asks. Every change is
saved as a person's correction, and the report of them stays in `term-fixes.<code>.json` until
the person dismisses it, so the review survives a restart.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, TypeAlias, cast

from backend.core.languages import Language
from backend.core.model import Cue
from backend.core.source_langs import SourceLanguage
from backend.core.subtitle_io import read_text_file, write_text_file
from backend.core.term_miss import Miss, copied, corrected, misheard, misses
from backend.core.translate import (
    GlossaryEntry,
    check_line,
    clean_line,
    glossary_block,
)
from backend.llm.ask import MAX_RETRIES, ChatFn, RepliesRejected, ReplyError, ask, parse_json_reply
from backend.llm.client import Message

BATCH_LINES = 8
EXTRA_CHARS = 3
"""Characters a fixed line may add or drop next to the term, for a particle or an article."""


@dataclass(frozen=True, slots=True)
class TermFix:
    cue_id: int
    before: str
    after: str
    terms: tuple[str, ...]
    """The listed translations the change wrote."""


@dataclass(frozen=True, slots=True)
class FixReport:
    fixes: tuple[TermFix, ...]
    looked: int
    """Lines the model was asked about."""
    unchecked: int
    """Lines of the review whose replies failed every attempt, so they stay as they were."""
    made_at_ms: int
    auto: bool = False
    """Made by a translation with term lists on, not by the person asking."""


@dataclass(frozen=True, slots=True)
class _Replace:
    """A line with misses: the model is told what to replace."""

    index: int
    found: tuple[Miss, ...]


@dataclass(frozen=True, slots=True)
class _Review:
    """A line whose talk says a listed term more often than its translation has it: the model
    judges."""

    index: int
    found: tuple[GlossaryEntry, ...]


_Line: TypeAlias = _Replace | _Review


def fixes_file(lang: Language) -> str:
    return f"term-fixes.{lang.file_code}.json"


def listed(entries: Sequence[GlossaryEntry]) -> tuple[str, ...]:
    """The translations the lists that are on write, each once."""
    return tuple(dict.fromkeys(e.zh for e in entries if e.zh))


def _heard(zh: str, entries: Sequence[GlossaryEntry], source: str) -> int:
    """How often the talk says the term that `zh` translates, in any of its spellings or as
    speech recognition misspelled it."""
    return max(
        (e.said_times(source) + len(misheard(e.term, e.said_pattern(), source)))
        for e in entries
        if e.zh == zh
    )


def suspects(cue: Cue, entries: Sequence[GlossaryEntry]) -> tuple[GlossaryEntry, ...]:
    """The entries whose term the talk of `cue` says more often than its translation has the
    listed translation."""
    if not cue.zh:
        return ()
    found: dict[str, GlossaryEntry] = {}
    for entry in entries:
        if (
            entry.zh
            and entry.zh not in found
            and _heard(entry.zh, entries, cue.src) > cue.zh.count(entry.zh)
        ):
            found[entry.zh] = entry
    return tuple(found.values())


def _places(text: str, words: Collection[str]) -> list[tuple[int, int]]:
    places: list[tuple[int, int]] = []
    for word in words:
        at = text.find(word)
        while at >= 0:
            places.append((at, at + len(word)))
            at = text.find(word, at + 1)
    return places


def _changed_beside(before: str, after: str, terms: Collection[str]) -> int | None:
    """How many characters other than spaces `after` changes from `before`, when each change
    writes one of `terms`, or adds or drops a few characters right beside one (an article, a
    particle). None when anything else changed: a word swapped for another away from a term."""
    places = _places(after, terms)
    changed = 0
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        writes = any(j1 < e and j2 > s for s, e in places)
        beside = tag != "replace" and any(
            j1 <= e + EXTRA_CHARS and j2 >= s - EXTRA_CHARS for s, e in places
        )
        if not (writes or beside):
            return None
        changed += max(len("".join(before[i1:i2].split())), len("".join(after[j1:j2].split())))
    return changed


def _accepted(expected: str, got: str, found: Sequence[Miss]) -> bool:
    """Whether the model's line `got` is the line with the misses replaced, `expected`, give or
    take a few characters of grammar next to a listed term: every listed term is there as often,
    no miss is left, and nothing away from a term changed."""
    wanted = {m.wanted for m in found}
    if any(got.count(w) != expected.count(w) for w in wanted):
        return False
    if any(got.count(m.wrong) > expected.count(m.wrong) for m in found):
        return False
    changed = _changed_beside(expected, got, wanted)
    return changed is not None and changed <= EXTRA_CHARS


def _kept(
    cue: Cue, after: str, found: Sequence[GlossaryEntry], entries: Sequence[GlossaryEntry]
) -> tuple[str, ...]:
    """The listed translations a reviewed change writes, when it may be kept: no more often than
    the talk says the term, and with every change beside one of them."""
    before = cue.zh
    added = {e.zh: after.count(e.zh) - before.count(e.zh) for e in found}
    added = {zh: n for zh, n in added.items() if n > 0}
    if not added or any(after.count(zh) > _heard(zh, entries, cue.src) for zh in added):
        return ()
    if _changed_beside(before, after, added) is None:
        return ()
    rest_after, rest_before = after, before
    for word in sorted(added, key=len, reverse=True):
        rest_after, rest_before = rest_after.replace(word, ""), rest_before.replace(word, "")
    # the spaces around a Latin name in a Chinese line go with it
    rest_after, rest_before = "".join(rest_after.split()), "".join(rest_before.split())
    blocks = SequenceMatcher(None, rest_after, rest_before, autojunk=False).get_matching_blocks()
    matched = sum(block.size for block in blocks)
    if len(rest_after) - matched > EXTRA_CHARS:
        return ()
    if len(rest_before) - matched > sum(len(w) * n for w, n in added.items()) + EXTRA_CHARS:
        return ()
    return tuple(added)


_REPLACE_SYSTEM = (
    "You correct names and terms in subtitle lines translated from {source} into {target}. "
    "The person's term list says how each term must be written, and a line's translation has "
    "written some of them wrongly.\n"
    "Each line gives its translation (translation) and what to fix in it (replace): each "
    '"wrong" text in the translation must become its "with" text, exactly as written.\n'
    "Replace them and change nothing else. Keep every other word and the punctuation as they "
    "are; change a word right next to a term only if the grammar of {target} needs it.\n"
    'Reply with JSON only: {{"lines": [{{"id": <id>, "text": "<the corrected translation>"}}]}}, '
    "one entry for every line, in the same order."
)


def _review_system(source: SourceLanguage, lang: Language, terms: Sequence[GlossaryEntry]) -> str:
    return (
        f"You check subtitle lines translated from {source.name} into {lang.prompt.target}. "
        f"The term list says how each term must be written in {lang.prompt.target}."
        f"{glossary_block(terms)}\n\n"
        "Each line gives its source text (source), its translation (translation), and the "
        "source of the lines just before and after it (before, after) as context.\n"
        "Decide by yourself whether the translation renders a listed term wrongly: a wrong or "
        "misspelled name, a sound-alike, a literal translation, or a term that speech "
        "recognition misheard in the source, so the source writes it another way.\n"
        "If it does, rewrite only that part so the term is written exactly as the list says. "
        "Keep every other word and the punctuation as they are.\n"
        "If it does not, return the translation unchanged, character for character.\n"
        'Reply with JSON only: {"lines": [{"id": <id>, "text": "<the translation>"}]}, one '
        "entry for every line, in the same order."
    )


def _messages(
    batch: Sequence[_Line], cues: Sequence[Cue], lang: Language, source: SourceLanguage
) -> list[Message]:
    lines: list[dict[str, Any]] = []
    if isinstance(batch[0], _Replace):
        system = _REPLACE_SYSTEM.format(source=source.name, target=lang.prompt.target)
        for line in cast("Sequence[_Replace]", batch):
            cue = cues[line.index]
            fixes = [{"wrong": m.wrong, "with": m.wanted} for m in line.found]
            lines.append({"id": cue.id, "translation": cue.zh, "replace": fixes})
    else:
        terms: dict[str, GlossaryEntry] = {}
        for line in cast("Sequence[_Review]", batch):
            for entry in line.found:
                terms.setdefault(entry.term, entry)
        system = _review_system(source, lang, tuple(terms.values()))
        for line in cast("Sequence[_Review]", batch):
            index = line.index
            cue = cues[index]
            lines.append(
                {
                    "id": cue.id,
                    "source": cue.src,
                    "translation": cue.zh,
                    "before": cues[index - 1].src if index > 0 else "",
                    "after": cues[index + 1].src if index + 1 < len(cues) else "",
                }
            )
    user = json.dumps({"lines": lines}, ensure_ascii=False)
    return [Message(role="system", content=system), Message(role="user", content=user)]


def _replies(text: str, ids: Collection[int]) -> dict[int, str]:
    doc = parse_json_reply(text)
    items = cast("dict[str, object]", doc).get("lines") if isinstance(doc, dict) else None
    if not isinstance(items, list):
        raise ReplyError('the reply must be {"lines": [{"id": n, "text": "..."}]}')
    got: dict[int, str] = {}
    for item in cast("list[object]", items):
        entry = cast("dict[str, object]", item) if isinstance(item, dict) else {}
        cue_id, line = entry.get("id"), entry.get("text")
        if type(cue_id) is not int or not isinstance(line, str) or cue_id not in ids:
            raise ReplyError(f"each entry needs one of the ids {sorted(ids)} and a text")
        got[cue_id] = line
    if missing := sorted(set(ids) - set(got)):
        raise ReplyError(f"missing ids {missing}")
    return got


def _replaced(
    line: _Replace,
    reply: str | None,
    cues: Sequence[Cue],
    lang: Language,
    source: SourceLanguage,
    entries: Sequence[GlossaryEntry],
) -> TermFix:
    """The fix of a line with misses: the model's line when it did only what it was told, else
    the line with the misses replaced as they stand."""
    cue = cues[line.index]
    expected = corrected(cue.zh, line.found)
    after = expected
    if reply is not None:
        said = source.of(cue.lang)
        got = clean_line(lang, reply.strip(), cue.src, said, entries)
        if _accepted(expected, got, line.found):
            try:
                check_line(lang, cue.id, got, cue.src, said)
                after = got
            except ReplyError:
                pass
    return TermFix(cue.id, cue.zh, after, tuple(dict.fromkeys(m.wanted for m in line.found)))


def _reviewed(
    line: _Review,
    reply: str,
    cues: Sequence[Cue],
    lang: Language,
    source: SourceLanguage,
    entries: Sequence[GlossaryEntry],
) -> TermFix | None:
    cue = cues[line.index]
    said = source.of(cue.lang)
    after = clean_line(lang, reply.strip(), cue.src, said, entries)
    if after == cue.zh or not (added := _kept(cue, after, line.found, entries)):
        return None
    # a kept change that fails a check is asked again; a change that is not kept never is
    check_line(lang, cue.id, after, cue.src, said)
    return TermFix(cue.id, cue.zh, after, added)


def _parse(
    text: str,
    batch: Sequence[_Line],
    cues: Sequence[Cue],
    lang: Language,
    source: SourceLanguage,
    entries: Sequence[GlossaryEntry],
) -> list[TermFix]:
    got = _replies(text, [cues[line.index].id for line in batch])
    fixes: list[TermFix] = []
    for line in batch:
        reply = got[cues[line.index].id]
        if isinstance(line, _Replace):
            fixes.append(_replaced(line, reply, cues, lang, source, entries))
        elif fix := _reviewed(line, reply, cues, lang, source, entries):
            fixes.append(fix)
    return fixes


def _wrong(cue: Cue, entries: Sequence[GlossaryEntry], terms: Sequence[str]) -> tuple[Miss, ...]:
    """What cue writes wrong for certain: a look-alike of a listed translation, and a spelling of
    a listed term the translation kept as the talk wrote it."""
    found = list(misses(cue.zh, terms))
    taken = [(m.start, m.stop) for m in found] + _places(cue.zh, terms)
    for entry in entries:
        for miss in copied(cue.zh, entry.term, entry.said_pattern(), cue.src, entry.zh):
            if all(miss.stop <= start or miss.start >= stop for start, stop in taken):
                found.append(miss)
                taken.append((miss.start, miss.stop))
    return tuple(sorted(found, key=lambda m: m.start))


def _lines(
    cues: Sequence[Cue],
    entries: Sequence[GlossaryEntry],
    *,
    only: Collection[int] | None,
    skip: Collection[int],
    review: bool,
) -> tuple[list[_Replace], list[_Review]]:
    terms = listed(entries)
    told: list[_Replace] = []
    reviews: list[_Review] = []
    for index, cue in enumerate(cues):
        if not cue.zh or cue.id in skip or (only is not None and cue.id not in only):
            continue
        if found := _wrong(cue, entries, terms):
            told.append(_Replace(index, found))
        elif review and (heard := suspects(cue, entries)):
            reviews.append(_Review(index, heard))
    return told, reviews


def correct(
    cues: Sequence[Cue],
    entries: Sequence[GlossaryEntry],
    chat: ChatFn,
    lang: Language,
    source: SourceLanguage,
    *,
    review: bool = True,
    auto: bool = False,
    only: Collection[int] | None = None,
    skip: Collection[int] = (),
    on_progress: Callable[[int, int], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    retries: int = MAX_RETRIES,
) -> FixReport:
    """Fix every line of `cues` (or of the ids `only`, less `skip`) with a miss of a listed
    translation of `entries`, and with `review` let the model judge the lines whose talk says a
    listed term more often than they have it. `auto` marks the report as made by a translation.
    `BATCH_LINES` lines go in each request.
    `on_progress(done, total)` follows the lines, and may raise to stop the run."""
    told, reviews = _lines(cues, entries, only=only, skip=skip, review=review)
    batches: list[Sequence[_Line]] = [
        *(told[at : at + BATCH_LINES] for at in range(0, len(told), BATCH_LINES)),
        *(reviews[at : at + BATCH_LINES] for at in range(0, len(reviews), BATCH_LINES)),
    ]
    total = len(told) + len(reviews)
    fixes: list[TermFix] = []
    unchecked = done = 0
    for batch in batches:
        if on_progress:
            on_progress(done, total)
        first, last = cues[batch[0].index].id, cues[batch[-1].index].id
        try:
            found, _ = ask(
                chat,
                _messages(batch, cues, lang, source),
                lambda text, batch=batch: _parse(text, batch, cues, lang, source, entries),
                reprompt=lambda reason: (
                    f"That reply was rejected: {reason}. Reply again with the complete JSON "
                    "for every line."
                ),
                label=f"term check of cues {first}-{last}",
                retries=retries,
                sleep=sleep,
            )
        except RepliesRejected:
            if isinstance(batch[0], _Replace):
                found = [
                    _replaced(line, None, cues, lang, source, entries)
                    for line in cast("Sequence[_Replace]", batch)
                ]
            else:
                found = []
                unchecked += len(batch)
        fixes.extend(found)
        done += len(batch)
    if on_progress:
        on_progress(total, total)
    fixes.sort(key=lambda f: f.cue_id)
    return FixReport(tuple(fixes), total, unchecked, time.time_ns() // 1_000_000, auto=auto)


def apply(cues: Sequence[Cue], report: FixReport) -> list[Cue]:
    """`cues` with the fixes of `report` written in."""
    fixed = {f.cue_id: f.after for f in report.fixes}
    return [replace(c, zh=fixed[c.id]) if c.id in fixed else c for c in cues]


def merged(old: FixReport | None, new: FixReport, ids: Collection[int]) -> FixReport:
    """The report after lines `ids` were translated again and `new` fixed some of them: the old
    fixes of other lines stay in the review."""
    if old is None:
        return new
    kept = tuple(f for f in old.fixes if f.cue_id not in ids)
    return FixReport(
        tuple(sorted((*kept, *new.fixes), key=lambda f: f.cue_id)),
        old.looked + new.looked,
        old.unchecked + new.unchecked,
        new.made_at_ms,
        auto=old.auto and new.auto,
    )


def write_report(folder: Path, lang: Language, report: FixReport) -> None:
    doc = {
        "made_at_ms": report.made_at_ms,
        "looked": report.looked,
        "unchecked": report.unchecked,
        "auto": report.auto,
        "fixes": [
            {"id": f.cue_id, "before": f.before, "after": f.after, "terms": list(f.terms)}
            for f in report.fixes
        ],
    }
    write_text_file(folder / fixes_file(lang), json.dumps(doc, ensure_ascii=False, indent=2) + "\n")


def read_report(folder: Path, lang: Language) -> FixReport | None:
    """The last report, or None when there is none or it is damaged."""
    path = folder / fixes_file(lang)
    if not path.is_file():
        return None
    try:
        doc = cast("dict[str, Any]", json.loads(read_text_file(path)))
        fixes = tuple(
            TermFix(int(f["id"]), str(f["before"]), str(f["after"]), tuple(map(str, f["terms"])))
            for f in doc["fixes"]
        )
        return FixReport(
            fixes,
            int(doc["looked"]),
            int(doc["unchecked"]),
            int(doc["made_at_ms"]),
            auto=doc.get("auto") is True,
        )
    except (ValueError, KeyError, TypeError, OSError):
        return None


def drop_report(folder: Path, lang: Language) -> None:
    (folder / fixes_file(lang)).unlink(missing_ok=True)
