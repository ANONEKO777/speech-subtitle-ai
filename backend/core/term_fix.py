"""Correct with term lists: the model reads the lines of a finished translation that may have a
listed term wrong and fixes only that, by its own judgement.

A line is looked at when its source says a listed term, or something speech recognition may
have made of it (king dedeat for King Dedede), more often than its translation has the wanted
form, or when its translation lacks the wanted form and has a near miss of it (德德大王 for
帝帝帝大王). A change
the model makes is kept only when it adds a wanted form and leaves the rest of the line as it
was, and when the line still passes the checks of the translate step. The kept changes are saved
as a person's corrections, and the report of them stays in `term-fixes.<code>.json` until the
person dismisses it, so the review survives a restart.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, cast

from backend.core.languages import Language
from backend.core.model import Cue
from backend.core.source_langs import SourceLanguage
from backend.core.subtitle_io import read_text_file, write_text_file
from backend.core.translate import (
    GlossaryEntry,
    check_line,
    clean_line,
    glossary_block,
)
from backend.llm.ask import MAX_RETRIES, ChatFn, RepliesRejected, ReplyError, ask, parse_json_reply
from backend.llm.client import Message

BATCH_LINES = 8
NEAR_CJK = 0.6
NEAR_LATIN = 0.75
MIN_HEARD_LATIN = 6
MIN_HEARD_CJK = 3
"""Terms shorter than these are not looked for misspelled in the source: too much looks like them."""
EXTRA_CHARS = 3
"""Characters a fixed line may add or drop beyond the term, for a particle or a space."""


@dataclass(frozen=True, slots=True)
class TermFix:
    cue_id: int
    before: str
    after: str
    terms: tuple[str, ...]
    """The wanted forms the change wrote."""


@dataclass(frozen=True, slots=True)
class FixReport:
    fixes: tuple[TermFix, ...]
    looked: int
    """Lines the model was asked about."""
    unchecked: int
    """Lines whose replies failed every attempt, so they stay as they were."""
    made_at_ms: int


def fixes_file(lang: Language) -> str:
    return f"term-fixes.{lang.file_code}.json"


def _near(wanted: str, text: str) -> bool:
    """Whether `text` has a stretch that looks like `wanted` and is not it."""
    if len(wanted) < 2 or wanted in text:
        return False
    shared = set(wanted.casefold()) & set(text.casefold())
    if 2 * len(shared) < len(set(wanted.casefold())):
        return False
    limit = NEAR_LATIN if wanted.isascii() else NEAR_CJK
    low, folded = wanted.casefold(), text.casefold()
    for size in range(max(2, len(wanted) - 1), len(wanted) + 2):
        for start in range(len(folded) - size + 1):
            if SequenceMatcher(None, folded[start : start + size], low).ratio() >= limit:
                return True
    return False


def _misheard(entry: GlossaryEntry, source: str) -> int:
    """How many stretches of `source` look like the term without being it, the way speech
    recognition misspells a name (king dedeat for King Dedede). A Latin term is matched from the
    start of a word with the same first letter; a short term is not matched at all."""
    low = entry.term.casefold()
    latin = low.isascii()
    if len(low) < (MIN_HEARD_LATIN if latin else MIN_HEARD_CJK):
        return 0
    text = entry.said_pattern().sub("\0", source.replace("\n", " " if latin else "")).casefold()
    if 2 * len(set(low) & set(text)) < len(set(low)):
        return 0
    limit = NEAR_LATIN if latin else NEAR_CJK
    count, start = 0, 0
    while start < len(text):
        if latin and (text[start] != low[0] or (start > 0 and text[start - 1].isalnum())):
            start += 1
            continue
        for size in range(len(low) - 1, len(low) + 2):
            if SequenceMatcher(None, text[start : start + size], low).ratio() >= limit:
                count, start = count + 1, start + size
                break
        else:
            start += 1
    return count


def _why(cue: Cue, entry: GlossaryEntry) -> str | None:
    """Why `cue` may have `entry` wrong, in words for the model, or None when it looks right: its
    source says the term, or something speech recognition may have made of it, more often than
    its translation has the wanted form, or its translation lacks the wanted form and has a near
    miss of it."""
    said, misheard, has = entry.said_times(cue.src), _misheard(entry, cue.src), cue.zh.count(entry.zh)
    if said + misheard > has:
        spelled = f" ({misheard} of them spelled another way by speech recognition)" if misheard else ""
        return (
            f'The source mentions "{entry.term}" {said + misheard} time(s){spelled}, '
            f'but the translation writes "{entry.zh}" only {has} time(s).'
        )
    if _near(entry.zh, cue.zh):
        return f'The translation has something close to "{entry.zh}" that is not it.'
    return None


def suspects(cue: Cue, entries: Sequence[GlossaryEntry]) -> tuple[GlossaryEntry, ...]:
    """The entries `cue` may have wrong (`_why`)."""
    if not cue.zh:
        return ()
    found: dict[str, GlossaryEntry] = {}
    for entry in entries:
        if entry.zh not in found and _why(cue, entry) is not None:
            found[entry.zh] = entry
    return tuple(found.values())


def _kept(before: str, after: str, terms: Sequence[GlossaryEntry]) -> tuple[str, ...]:
    """The wanted forms `after` adds, when the rest of it is `before` less the near misses they
    replace: nothing else may be added, and no more is dropped than the added terms and a few
    characters. The wanted forms `before` already had are set aside on both sides."""
    added = {e.zh: after.count(e.zh) - before.count(e.zh) for e in terms if after.count(e.zh) > before.count(e.zh)}
    if not added:
        return ()
    rest_after, rest_before = after, before
    for word in sorted(added, key=len, reverse=True):
        rest_after, rest_before = rest_after.replace(word, ""), rest_before.replace(word, "")
    matched = sum(block.size for block in SequenceMatcher(None, rest_after, rest_before).get_matching_blocks())
    new_chars = len(rest_after) - matched
    dropped = len(rest_before) - matched
    if new_chars > EXTRA_CHARS or dropped > sum(len(w) * n for w, n in added.items()) + EXTRA_CHARS:
        return ()
    return tuple(added)


def _messages(
    batch: Sequence[tuple[int, Sequence[GlossaryEntry]]],
    cues: Sequence[Cue],
    lang: Language,
    source: SourceLanguage,
) -> list[Message]:
    terms: dict[str, GlossaryEntry] = {}
    for _, found in batch:
        for entry in found:
            terms.setdefault(entry.term, entry)
    system = (
        f"You check subtitle lines translated from {source.name} into {lang.prompt.target}. "
        f"The term list says how each term must be written in {lang.prompt.target}."
        f"{glossary_block(tuple(terms.values()))}\n\n"
        "Each line gives its source text (source), its translation (translation), the source "
        "of the lines just before and after it (before, after) as context, and why it was "
        "picked (why).\n"
        "Decide by yourself whether the translation renders a listed term wrongly: a wrong or "
        "misspelled name, a sound-alike, a literal translation, or a term that speech "
        "recognition misheard in the source, so the source writes it another way.\n"
        "If it does, rewrite only that part so the term is written exactly as the list says. "
        "Keep every other word and the punctuation as they are.\n"
        "If it does not, return the translation unchanged, character for character.\n"
        'Reply with JSON only: {"lines": [{"id": <id>, "text": "<the translation>"}]}, one '
        "entry for every line, in the same order."
    )
    lines: list[dict[str, Any]] = []
    for index, found in batch:
        cue = cues[index]
        lines.append(
            {
                "id": cue.id,
                "source": cue.src,
                "translation": cue.zh,
                "before": cues[index - 1].src if index > 0 else "",
                "after": cues[index + 1].src if index + 1 < len(cues) else "",
                "why": " ".join(why for entry in found if (why := _why(cue, entry)) is not None),
            }
        )
    user = json.dumps({"lines": lines}, ensure_ascii=False)
    return [Message(role="system", content=system), Message(role="user", content=user)]


def _parse(
    text: str,
    batch: Sequence[tuple[int, Sequence[GlossaryEntry]]],
    cues: Sequence[Cue],
    lang: Language,
    source: SourceLanguage,
    entries: Sequence[GlossaryEntry],
) -> list[TermFix]:
    doc = parse_json_reply(text)
    items = cast("dict[str, object]", doc).get("lines") if isinstance(doc, dict) else None
    if not isinstance(items, list):
        raise ReplyError('the reply must be {"lines": [{"id": n, "text": "..."}]}')
    wanted = {cues[index].id: (index, found) for index, found in batch}
    got: dict[int, str] = {}
    for item in cast("list[object]", items):
        entry = cast("dict[str, object]", item) if isinstance(item, dict) else {}
        cue_id, line = entry.get("id"), entry.get("text")
        if type(cue_id) is not int or not isinstance(line, str) or cue_id not in wanted:
            raise ReplyError(f"each entry needs one of the ids {sorted(wanted)} and a text")
        got[cue_id] = line
    if missing := sorted(set(wanted) - set(got)):
        raise ReplyError(f"missing ids {missing}")
    fixes: list[TermFix] = []
    for cue_id, line in got.items():
        index, found = wanted[cue_id]
        cue = cues[index]
        said = source.of(cue.lang)
        after = clean_line(lang, line.strip(), cue.src, said, entries)
        if after == cue.zh:
            continue
        if added := _kept(cue.zh, after, found):
            # a term fix that fails a check is asked again; a change that is not kept never is
            check_line(lang, cue_id, after, cue.src, said)
            fixes.append(TermFix(cue_id, cue.zh, after, added))
    return fixes


def correct(
    cues: Sequence[Cue],
    entries: Sequence[GlossaryEntry],
    chat: ChatFn,
    lang: Language,
    source: SourceLanguage,
    *,
    on_progress: Callable[[int, int], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    retries: int = MAX_RETRIES,
) -> FixReport:
    """Ask the model about every line that may have a listed term wrong, `BATCH_LINES` at a
    time. `on_progress(done, total)` follows the lines, and may raise to stop the run."""
    looked = [(index, found) for index, cue in enumerate(cues) if (found := suspects(cue, entries))]
    fixes: list[TermFix] = []
    unchecked = 0
    for start in range(0, len(looked), BATCH_LINES):
        if on_progress:
            on_progress(start, len(looked))
        batch = looked[start : start + BATCH_LINES]
        first, last = cues[batch[0][0]].id, cues[batch[-1][0]].id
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
            unchecked += len(batch)
            continue
        fixes.extend(found)
    if on_progress:
        on_progress(len(looked), len(looked))
    return FixReport(tuple(fixes), len(looked), unchecked, time.time_ns() // 1_000_000)


def write_report(folder: Path, lang: Language, report: FixReport) -> None:
    doc = {
        "made_at_ms": report.made_at_ms,
        "looked": report.looked,
        "unchecked": report.unchecked,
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
        return FixReport(fixes, int(doc["looked"]), int(doc["unchecked"]), int(doc["made_at_ms"]))
    except (ValueError, KeyError, TypeError, OSError):
        return None


def drop_report(folder: Path, lang: Language) -> None:
    (folder / fixes_file(lang)).unlink(missing_ok=True)
