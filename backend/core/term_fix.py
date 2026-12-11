"""Correct with term lists: a finished translation gets the listed terms right.

The lists are the authority. A stretch of a translated line that looks like a listed translation
and is in no list that is on (德德大王 where the list wants 帝帝帝大王) is a miss (`term_miss`),
and so is a spelling of the term the translation kept as the talk wrote it. A miss changes the
line by itself only on strong evidence:

- the talk of the line says the term (a listed spelling, or what speech recognition made of it),
- the translation has the listed translation fewer times than the talk says the term,
- the miss is a whole word (`term_miss` never offers a stretch cut from a longer word), and
- the model, asked whether that stretch in that line means that term, says yes.

The model is then told which stretch to replace with which term, and its line is kept only when
that is all it changed, give or take a word of grammar next to the term; otherwise the stretch
is replaced as it stands. A miss with weaker evidence changes nothing: it is offered in the review
as a suggestion the person applies with one click, or ignores. A Latin look-alike whose talk does
not say the term is not even offered, since a word like Unit or Kirkby is far more often a word
of its own than a misspelling of Unity or Kirby.

The model also reads, by its own judgement, the lines whose talk says a listed term more often
than the translation has it and that have no miss. Such a change is kept only when it puts the
listed term in place of a word or two, no more often than the talk says it, and changes nothing
away from it.

Both run after every translation with term lists on, and when the person asks. Every change is
saved as a person's correction, and the report of the changes and the suggestions stays in
`term-fixes.<code>.json` until the person dismisses it, so the review survives a restart.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, TypeAlias, TypeVar, cast

from backend.core.languages import Language
from backend.core.model import Cue
from backend.core.source_langs import SourceLanguage
from backend.core.subtitle_io import read_text_file, write_text_file
from backend.core.term_miss import (
    PARTICLES,
    Miss,
    copied,
    corrected,
    is_cjk,
    misheard,
    misses,
    pattern,
)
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
EXTRA_UNITS = 1
"""Words a reviewed change may take out beyond the length of the term it writes in their place:
國王 may become 帝帝帝大王, a clause may not."""

_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class TermFix:
    cue_id: int
    before: str
    after: str
    terms: tuple[str, ...]
    """The listed translations the change writes."""
    suggested: bool = False
    """Only offered: the evidence was too weak to change the line, which keeps `before` until the
    person applies `after`."""


@dataclass(frozen=True, slots=True)
class FixReport:
    fixes: tuple[TermFix, ...]
    looked: int
    """Lines the model was asked about."""
    unchecked: int
    """Lines whose replies failed every attempt: they stay as they were, and their misses are
    only offered."""
    made_at_ms: int
    auto: bool = False
    """Made by a translation with term lists on, not by the person asking."""


@dataclass(frozen=True, slots=True)
class _Question:
    """A miss in a line whose talk says the term more often than the translation has it: the
    model is asked whether the stretch translates the words of the talk that say the term. It is
    shown neither the term nor its listed translation: shown them, the model said no to the
    misspellings it was asked about, because they differ from the list."""

    index: int
    miss: Miss
    heard: tuple[str, ...]
    """How the talk of the line writes the term, once for each time it says it: a listed
    spelling, or what speech recognition made of it. Listed once, a name said twice and
    translated right once was judged already translated."""


@dataclass(frozen=True, slots=True)
class _Replace:
    """A line with misses the model confirmed: it is told what to replace."""

    index: int
    found: tuple[Miss, ...]


@dataclass(frozen=True, slots=True)
class _Review:
    """A line with no miss whose talk says a listed term more often than its translation has
    it: the model judges."""

    index: int
    found: tuple[GlossaryEntry, ...]


_Line: TypeAlias = _Replace | _Review


def fixes_file(lang: Language) -> str:
    return f"term-fixes.{lang.file_code}.json"


def listed(entries: Sequence[GlossaryEntry]) -> tuple[str, ...]:
    """The translations the lists that are on write, each once."""
    return tuple(dict.fromkeys(e.zh for e in entries if e.zh))


def _said(entry: GlossaryEntry, source: str) -> int:
    """How often the talk says `entry`'s term, in any of its spellings or as speech recognition
    misspelled it."""
    return entry.said_times(source) + len(misheard(entry.term, entry.said_pattern(), source))


def _heard(zh: str, entries: Sequence[GlossaryEntry], source: str) -> int:
    """How often the talk says the term that `zh` translates."""
    return max(_said(e, source) for e in entries if e.zh == zh)


def _spelled(zh: str) -> re.Pattern[str]:
    """How a listed translation is found in a line: in any capitalisation, since the model may
    not rewrite a correct "lightmap" as "Lightmap", and as a whole word where it starts or ends
    with a Latin letter or digit, so "unity" in "community" is not "Unity"."""
    return pattern(zh)


def _times(zh: str, text: str) -> int:
    return len(_spelled(zh).findall(text))


def _wanting(zh: str, cue: Cue, entries: Sequence[GlossaryEntry]) -> int:
    """How many more times the talk of `cue` says the term that `zh` translates than its
    translation has `zh`."""
    return _heard(zh, entries, cue.src) - _times(zh, cue.zh)


def suspects(cue: Cue, entries: Sequence[GlossaryEntry]) -> tuple[GlossaryEntry, ...]:
    """The entries whose term the talk of `cue` says more often than its translation has the
    listed translation."""
    if not cue.zh:
        return ()
    found: dict[str, GlossaryEntry] = {}
    for entry in entries:
        if entry.zh and entry.zh not in found and _wanting(entry.zh, cue, entries) > 0:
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


_ARTICLES = frozenset({"a", "an", "the"})


_JA_PARTICLES = frozenset("のがはをにでともへ")
"""Japanese words that stand next to a term in a review without being a new name. Only
`_brings_in` uses them: in `term_miss` the same kana would make あなた a look-alike of ひなた."""


def _brings_in(
    before: str, after: str, j1: int, j2: int, places: Sequence[tuple[int, int]]
) -> bool:
    """Whether `after[j1:j2]`, away from the terms written in it, holds a word that `before` does
    not have and that is no article or particle: a name or word the model put in beside a term
    (他生氣了 becoming 帝帝帝大王,卡比生氣了)."""
    beside = "".join(after[k] for k in range(j1, j2) if not any(s <= k < e for s, e in places))
    return any(
        not (
            word in PARTICLES
            or word in _JA_PARTICLES
            or word.casefold() in _ARTICLES
            or word in before
        )
        for word in _UNIT.findall(beside)
    )


def _changed_beside(before: str, after: str, terms: Collection[str]) -> int | None:
    """How many characters other than spaces `after` changes from `before`, when each change
    writes one of `terms`, or adds or drops a few characters right beside one (an article, a
    particle). None when anything else changed: a word swapped for another away from a term, or
    a name or word put in that the line lacked."""
    places = _places(after, terms)
    changed = 0
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        writes = any(j1 < e and j2 > s for s, e in places)
        beside = tag != "replace" and any(
            j1 <= e + EXTRA_CHARS and j2 >= s - EXTRA_CHARS for s, e in places
        )
        if not (writes or beside) or _brings_in(before, after, j1, j2, places):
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


_TERM = "\0"
_CJK_CHAR = "぀-ヿ㐀-䶿一-鿿가-힯豈-﫿"
_UNIT = re.compile(rf"\0|[{_CJK_CHAR}]|[^\W{_CJK_CHAR}]+")


def _units(text: str, terms: Collection[str] = ()) -> list[str]:
    """`text` as the units a person counts it in, a character of a CJK script and a word of any
    other, with each of `terms` one unit of its own."""
    for term in sorted(terms, key=len, reverse=True):
        text = text.replace(term, _TERM)
    return _UNIT.findall(text)


def _in_place(before: str, after: str, added: Collection[str]) -> bool:
    """Whether the `added` terms `after` writes take the place of a word or two of `before` each:
    not added on with nothing taken out, and not in place of a whole clause."""
    old, new = _units(before, added), _units(after, added)
    terms = new.count(_TERM) - old.count(_TERM)
    blocks = SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks()
    removed = len(old) - sum(block.size for block in blocks)
    longest = max(len(_units(term)) for term in added)
    return terms <= removed <= terms * longest + EXTRA_UNITS


def _kept(
    cue: Cue, after: str, found: Sequence[GlossaryEntry], entries: Sequence[GlossaryEntry]
) -> tuple[str, ...]:
    """The listed translations a reviewed change writes, when it may be kept: no more often than
    the talk says the term, each in place of a word or two, with every change beside one of
    them, and none in place of what an enabled list wants written."""
    before = cue.zh
    added = {e.zh: _times(e.zh, after) - _times(e.zh, before) for e in found}
    added = {zh: n for zh, n in added.items() if n > 0}
    if not added or any(_times(zh, after) > _heard(zh, entries, cue.src) for zh in added):
        return ()
    if any(_times(e.zh, after) < _times(e.zh, before) for e in entries if e.zh):
        return ()
    if _changed_beside(before, after, added) is None or not _in_place(before, after, added):
        return ()
    rest_after, rest_before = after, before
    for word in sorted(added, key=len, reverse=True):
        spelled = _spelled(word)
        rest_after, rest_before = spelled.sub("", rest_after), spelled.sub("", rest_before)
    # the spaces around a Latin name in a Chinese line go with it
    rest_after, rest_before = "".join(rest_after.split()), "".join(rest_before.split())
    blocks = SequenceMatcher(None, rest_after, rest_before, autojunk=False).get_matching_blocks()
    matched = sum(block.size for block in blocks)
    if len(rest_after) - matched > EXTRA_CHARS:
        return ()
    if len(rest_before) - matched > sum(len(w) * n for w, n in added.items()) + EXTRA_CHARS:
        return ()
    return tuple(added)


_ASK_SYSTEM = (
    "You check names and terms in subtitle lines translated from {source} into {target}.\n"
    "Each question gives a line's source text (source), its translation (translation), a "
    "stretch of the translation (stretch, marked in the translation with ⟦ ⟧) and the words "
    "of the source that it may translate (in_source, once for each time the source says "
    "them): the stretch counts if it translates any one of those mentions.\n"
    'Answer "yes" if the stretch is the translation of in_source, and "no" if the stretch '
    "translates other words of the source.\n"
    'Reply with JSON only: {{"answers": [{{"id": <id>, "answer": "yes" or "no"}}]}}, one '
    "entry for every question, in the same order."
)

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


def _marked(zh: str, miss: Miss) -> str:
    return f"{zh[: miss.start]}⟦{miss.wrong}⟧{zh[miss.stop :]}"


def _ask_messages(
    batch: Sequence[_Question], cues: Sequence[Cue], lang: Language, source: SourceLanguage
) -> list[Message]:
    system = _ASK_SYSTEM.format(source=source.name, target=lang.prompt.target)
    questions = [
        {
            "id": at,
            "source": cues[q.index].src,
            "translation": _marked(cues[q.index].zh, q.miss),
            "stretch": q.miss.wrong,
            "in_source": list(q.heard),
        }
        for at, q in enumerate(batch)
    ]
    user = json.dumps({"questions": questions}, ensure_ascii=False)
    return [Message(role="system", content=system), Message(role="user", content=user)]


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


def _items(text: str, key: str, ids: Collection[int], field: str) -> dict[int, object]:
    """The `field` of each entry of the reply's `key` list, by id, when every id is there."""
    doc = parse_json_reply(text)
    items = cast("dict[str, object]", doc).get(key) if isinstance(doc, dict) else None
    if not isinstance(items, list):
        raise ReplyError(f'the reply must be {{"{key}": [{{"id": n, "{field}": "..."}}]}}')
    got: dict[int, object] = {}
    for item in cast("list[object]", items):
        entry = cast("dict[str, object]", item) if isinstance(item, dict) else {}
        cue_id, value = entry.get("id"), entry.get(field)
        if type(cue_id) is not int or not isinstance(value, str | bool) or cue_id not in ids:
            raise ReplyError(f"each entry needs one of the ids {sorted(ids)} and a {field}")
        got[cue_id] = value
    if missing := sorted(set(ids) - set(got)):
        raise ReplyError(f"missing ids {missing}")
    return got


def _replies(text: str, ids: Collection[int]) -> dict[int, str]:
    got = _items(text, "lines", ids, "text")
    if bad := sorted(i for i, line in got.items() if not isinstance(line, str)):
        raise ReplyError(f"the text of ids {bad} must be a string")
    return cast("dict[int, str]", got)


def _answers(text: str, count: int) -> list[bool]:
    """Which of `count` questions the reply answers yes. Anything but a yes is a no."""
    got = _items(text, "answers", range(count), "answer")
    return [got[at] is True or str(got[at]).strip().casefold() == "yes" for at in range(count)]


def _replaced(
    line: _Replace,
    reply: str | None,
    cues: Sequence[Cue],
    lang: Language,
    source: SourceLanguage,
    entries: Sequence[GlossaryEntry],
) -> TermFix:
    """The fix of a line with confirmed misses: the model's line when it did only what it was
    told, else the line with the misses replaced as they stand."""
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
    """The misses of `cue`: a look-alike of a listed translation, and a spelling of a listed term
    the translation kept as the talk wrote it."""
    found = list(misses(cue.zh, terms))
    taken = [(m.start, m.stop) for m in found] + _places(cue.zh, terms)
    for entry in entries:
        for miss in copied(cue.zh, entry.term, entry.said_pattern(), cue.src, entry.zh):
            if all(miss.stop <= start or miss.start >= stop for start, stop in taken):
                found.append(miss)
                taken.append((miss.start, miss.stop))
    return tuple(sorted(found, key=lambda m: m.start))


def _question(index: int, miss: Miss, cue: Cue, entries: Sequence[GlossaryEntry]) -> _Question:
    """The question about `miss`, with the entry of its listed translation the talk of `cue`
    says most and how the talk writes it."""
    entry = max((e for e in entries if e.zh == miss.wanted), key=lambda e: _said(e, cue.src))
    talk = cue.src.replace("\n", " ")
    heard = [m.group() for m in entry.said_pattern().finditer(talk)]
    heard += misheard(entry.term, entry.said_pattern(), cue.src)
    return _Question(index, miss, tuple(heard))


@dataclass(frozen=True, slots=True)
class _Plan:
    questions: list[_Question]
    offered: dict[int, tuple[Miss, ...]]
    """Lines whose misses are only offered, by cue index."""
    reviews: list[_Review]


def _plan(
    cues: Sequence[Cue],
    entries: Sequence[GlossaryEntry],
    *,
    only: Collection[int] | None,
    skip: Collection[int],
    review: bool,
) -> _Plan:
    terms = listed(entries)
    plan = _Plan([], {}, [])
    for index, cue in enumerate(cues):
        if not cue.zh or cue.id in skip or (only is not None and cue.id not in only):
            continue
        asked = len(plan.questions)
        weak: list[Miss] = []
        for miss in _wrong(cue, entries, terms):
            if _wanting(miss.wanted, cue, entries) > 0:
                plan.questions.append(_question(index, miss, cue, entries))
            elif is_cjk(miss.wanted) or is_cjk(miss.wrong):
                weak.append(miss)
        if weak:
            plan.offered[index] = tuple(weak)
        if weak or len(plan.questions) > asked:
            continue
        if review and (heard := suspects(cue, entries)):
            plan.reviews.append(_Review(index, heard))
    return plan


def _confirmed(
    questions: Sequence[_Question],
    yes: Sequence[bool],
    cues: Sequence[Cue],
    entries: Sequence[GlossaryEntry],
) -> tuple[dict[int, tuple[Miss, ...]], dict[int, tuple[Miss, ...]]]:
    """The misses to replace and the misses to offer, by cue index. A line takes no more
    replacements of a term than its translation lacks of it; a miss the model said no to, or
    one past that count, is offered instead, unless its line changes anyway."""
    sure: dict[int, list[Miss]] = {}
    unsure: dict[int, list[Miss]] = {}
    for question, said_yes in zip(questions, yes, strict=True):
        cue = cues[question.index]
        wanted = question.miss.wanted
        taken = sum(m.wanted == wanted for m in sure.get(question.index, ()))
        if said_yes and taken < _wanting(wanted, cue, entries):
            sure.setdefault(question.index, []).append(question.miss)
        else:
            unsure.setdefault(question.index, []).append(question.miss)
    offered = {i: tuple(found) for i, found in unsure.items() if i not in sure}
    return {i: tuple(found) for i, found in sure.items()}, offered


def _chunks(items: Sequence[_T]) -> Iterator[Sequence[_T]]:
    return (items[at : at + BATCH_LINES] for at in range(0, len(items), BATCH_LINES))


def _offer(cue: Cue, found: Sequence[Miss]) -> TermFix:
    terms = tuple(dict.fromkeys(m.wanted for m in found))
    return TermFix(cue.id, cue.zh, corrected(cue.zh, found), terms, suggested=True)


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
    translation of `entries` that has strong evidence, offer the misses that have less, and with
    `review` let the model judge the lines with no miss whose talk says a listed term more often
    than they have it. `auto` marks the report as made by a translation. Each question goes in a
    request of its own: in a batch, the model's answer to one changed with the others asked
    beside it. `BATCH_LINES` lines go in each request after that. `on_progress(done, total)`
    follows the lines, and may raise to stop the run."""
    plan = _plan(cues, entries, only=only, skip=skip, review=review)
    asked_lines = {q.index for q in plan.questions}
    total = len(asked_lines) + len(plan.reviews)
    done = 0
    unchecked: set[int] = set()
    yes: list[bool] = []

    def run(messages: list[Message], parse: Callable[[str], _T], label: str) -> _T:
        if on_progress:
            on_progress(done, total)
        found, _ = ask(
            chat,
            messages,
            parse,
            reprompt=lambda reason: (
                f"That reply was rejected: {reason}. Reply again with the complete JSON "
                "for every entry."
            ),
            label=label,
            retries=retries,
            sleep=sleep,
        )
        return found

    for batch in ([q] for q in plan.questions):
        first, last = cues[batch[0].index].id, cues[batch[-1].index].id
        try:
            yes.extend(
                run(
                    _ask_messages(batch, cues, lang, source),
                    lambda text, batch=batch: _answers(text, len(batch)),
                    f"term question about cues {first}-{last}",
                )
            )
        except RepliesRejected:
            yes.extend(False for _ in batch)
            unchecked.update(q.index for q in batch)
        done = len({q.index for q in plan.questions[: len(yes)]})
    sure, unsure = _confirmed(plan.questions, yes, cues, entries)
    offered = {i: found for i, found in plan.offered.items() if i not in sure}
    for index, found in unsure.items():
        offered[index] = tuple(sorted((*offered.get(index, ()), *found), key=lambda m: m.start))

    fixes: list[TermFix] = [_offer(cues[i], found) for i, found in offered.items()]
    told = [_Replace(index, found) for index, found in sorted(sure.items())]
    batches: list[Sequence[_Line]] = [*_chunks(told), *_chunks(plan.reviews)]
    for batch in batches:
        first, last = cues[batch[0].index].id, cues[batch[-1].index].id
        try:
            found = run(
                _messages(batch, cues, lang, source),
                lambda text, batch=batch: _parse(text, batch, cues, lang, source, entries),
                f"term check of cues {first}-{last}",
            )
        except RepliesRejected:
            if isinstance(batch[0], _Replace):
                found = [
                    _replaced(line, None, cues, lang, source, entries)
                    for line in cast("Sequence[_Replace]", batch)
                ]
            else:
                found = []
                unchecked.update(line.index for line in batch)
        fixes.extend(found)
        if isinstance(batch[0], _Review):
            done += len(batch)
    if on_progress:
        on_progress(total, total)
    fixes.sort(key=lambda f: f.cue_id)
    made_at = time.time_ns() // 1_000_000
    return FixReport(tuple(fixes), total, len(unchecked), made_at, auto=auto)


def apply(cues: Sequence[Cue], report: FixReport) -> list[Cue]:
    """`cues` with the fixes of `report` written in. A suggestion waits for the person."""
    fixed = {f.cue_id: f.after for f in report.fixes if not f.suggested}
    return [replace(c, zh=fixed[c.id]) if c.id in fixed else c for c in cues]


def changes(report: FixReport) -> bool:
    """Whether `report` changed a line, not only offered one."""
    return any(not f.suggested for f in report.fixes)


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
            {
                "id": f.cue_id,
                "before": f.before,
                "after": f.after,
                "terms": list(f.terms),
                **({"suggested": True} if f.suggested else {}),
            }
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
            TermFix(
                int(f["id"]),
                str(f["before"]),
                str(f["after"]),
                tuple(map(str, f["terms"])),
                suggested=f.get("suggested") is True,
            )
            for f in doc["fixes"]
        )
        return FixReport(
            fixes,
            int(doc["looked"]),
            int(doc["unchecked"]),
            int(doc["made_at_ms"]),
            auto=doc.get("auto") is True,
        )
    except (ValueError, KeyError, TypeError, OSError, AttributeError):
        return None


def drop_report(folder: Path, lang: Language) -> None:
    (folder / fixes_file(lang)).unlink(missing_ok=True)
