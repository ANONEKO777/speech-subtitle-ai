"""Telling a wrong rendering of a listed term from ordinary words.

A term list says how a term must be written (帝帝帝大王 for King Dedede). A stretch of a
translated line that looks like a listed translation and is not one (德德大王, 帝帝大王,
德德德大王) is a miss, and the lists win: it is replaced. A stretch that is itself the listed
translation of an entry that is on is never a miss. That is how a person keeps a name that
really is different: they list it too.

Chinese, Japanese and Korean are compared character by character, since they write no spaces
between words. A script with spaces is compared word by word.

The source side asks the same question of the talk: how often a line says something speech
recognition may have made of a listed term (king dedeat for King Dedede).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import pairwise

NEAR_CJK = 0.6
"""Share of a listed translation a stretch must keep to be taken for it."""
NEAR_LATIN = 0.75
NEAR_LATIN_INITIALS = 0.5
"""For a name of two or more words whose stretch has as many words with the same first letters
(Waldo D for Waddle Dee): the initials carry most of the likeness."""
MIN_CJK = 3
MIN_LATIN = 4
MIN_HEARD_LATIN = 6
"""Letters a term needs before the talk is searched for misspellings of it: shorter words look
like too much."""

_HIDDEN = "\0"
_WORD = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*")


def is_cjk(text: str) -> bool:
    """Whether `text` has a Chinese, Japanese or Korean character."""
    return any(
        0x3040 <= (o := ord(ch)) <= 0x30FF
        or 0x3400 <= o <= 0x9FFF
        or 0xAC00 <= o <= 0xD7AF
        or 0x1100 <= o <= 0x11FF
        or 0x3130 <= o <= 0x318F
        or 0xF900 <= o <= 0xFAFF
        or 0xFF66 <= o <= 0xFF9F
        or o >= 0x20000
        for ch in text
    )


@dataclass(frozen=True, slots=True)
class Miss:
    """`wrong`, at `start` in a line, written where the list wants `wanted`."""

    start: int
    wrong: str
    wanted: str

    @property
    def stop(self) -> int:
        return self.start + len(self.wrong)


def pattern(term: str) -> re.Pattern[str]:
    """`term` in any capitalisation. A term that starts or ends with a Latin letter or digit is
    matched as a whole word there."""
    text = re.escape(term)
    if term[0].isascii() and term[0].isalnum():
        text = rf"(?<![A-Za-z0-9]){text}"
    if term[-1].isascii() and term[-1].isalnum():
        text = rf"{text}(?![A-Za-z0-9])"
    return re.compile(text, re.IGNORECASE)


def _hide(text: str, terms: Sequence[str]) -> str:
    """`text` with each of `terms` blanked out, keeping every other character where it was."""
    for term in sorted(set(terms), key=len, reverse=True):
        text = pattern(term).sub(lambda m: _HIDDEN * len(m.group()), text)
    return text


def _wordlike(span: str) -> bool:
    """Whether `span` could be one name: letters and the marks names are written with, no
    punctuation, space or hidden listed term."""
    return all(ch.isalnum() or ch in "・·ー" for ch in span)


def _one_repeat(text: str) -> bool:
    return len(text) >= 2 and len(set(text)) == 1


def _cjk_likeness(span: str, wanted: str) -> float:
    """The share of `wanted` that `span` keeps, or 0 when `span` is not a rendering of it.

    `span` must be about as long as `wanted`, share a run of two characters with it, and stop
    where it does: a span with an extra character at either end reaches into the words around
    the term. A run of one character said again in place of another such run counts as kept,
    the way 德德 is said for 帝帝帝."""
    if len(span) < MIN_CJK or abs(len(span) - len(wanted)) > 1 or span == wanted:
        return 0.0
    ops = SequenceMatcher(None, wanted, span, autojunk=False).get_opcodes()
    if ops[0][0] == "insert" or ops[-1][0] == "insert":
        return 0.0
    if not any(tag == "equal" and i2 - i1 >= 2 for tag, i1, i2, _, _ in ops):
        return 0.0
    kept = 0
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            kept += i2 - i1
        elif tag == "replace" and _one_repeat(wanted[i1:i2]) and _one_repeat(span[j1:j2]):
            kept += min(i2 - i1, j2 - j1)
    return kept / len(wanted)


def _capitalised(word: str) -> bool:
    return word[:1].isupper()


def _latin_likeness(words: Sequence[str], wanted: Sequence[str], *, names: bool) -> float:
    """How alike the words of a stretch and of a term are, or 0 when they are not alike. With
    `names`, a stretch must be capitalised where the term is, as a name is in a translation;
    speech recognition writes a misheard name in lower case as often as not."""
    joined, term = "".join(words).casefold(), "".join(wanted).casefold()
    if joined == term or joined[:1] != term[:1]:
        return 0.0
    if names:
        if all(map(_capitalised, wanted)) and not all(map(_capitalised, words)):
            return 0.0
        if _capitalised(wanted[0]) and not _capitalised(words[0]):
            return 0.0
    same_initials = len(words) == len(wanted) >= 2 and all(
        w[0].casefold() == t[0].casefold() for w, t in zip(words, wanted, strict=True)
    )
    low, high = (0.5, 1.6) if same_initials else (0.8, 1.25)
    if not low <= len(joined) / len(term) <= high:
        return 0.0
    ratio = SequenceMatcher(None, term, joined, autojunk=False).ratio()
    return ratio if ratio >= (NEAR_LATIN_INITIALS if same_initials else NEAR_LATIN) else 0.0


@dataclass(frozen=True, slots=True)
class _Found:
    start: int
    stop: int
    likeness: float
    wanted: str


def _cjk_found(text: str, wanted: str) -> list[_Found]:
    found: list[_Found] = []
    for size in range(max(MIN_CJK, len(wanted) - 1), len(wanted) + 2):
        for start in range(len(text) - size + 1):
            span = text[start : start + size]
            if _wordlike(span) and (score := _cjk_likeness(span, wanted)) >= NEAR_CJK:
                found.append(_Found(start, start + size, score, wanted))
    return found


def _latin_found(text: str, wanted: str, *, names: bool) -> list[_Found]:
    words = list(_WORD.finditer(text))
    term = _WORD.findall(wanted)
    if not term or len("".join(term)) < MIN_LATIN:
        return []
    found: list[_Found] = []
    for size in range(max(1, len(term) - 1), len(term) + 2):
        for at in range(len(words) - size + 1):
            run = words[at : at + size]
            if any(text[a.end() : b.start()] != " " for a, b in pairwise(run)):
                continue
            start, stop = run[0].start(), run[-1].end()
            score = _latin_likeness([m.group() for m in run], term, names=names)
            if score:
                found.append(_Found(start, stop, score, wanted))
    return found


def _found(text: str, wanted: str, *, names: bool) -> list[_Found]:
    if is_cjk(wanted):
        return _cjk_found(text, wanted) if len(wanted) >= MIN_CJK else []
    return _latin_found(text, wanted, names=names)


def _apart(found: list[_Found]) -> list[_Found]:
    """The likeliest stretches that do not overlap. On a tie, the one closest to the length of
    its listed translation, so a stretch does not take in the next word."""
    found.sort(key=lambda f: (-f.likeness, abs(f.stop - f.start - len(f.wanted)), f.start))
    taken: list[_Found] = []
    for f in found:
        if all(f.stop <= t.start or f.start >= t.stop for t in taken):
            taken.append(f)
    return sorted(taken, key=lambda f: f.start)


def misses(line: str, listed: Sequence[str]) -> tuple[Miss, ...]:
    """The stretches of the translated `line` that look like one of the `listed` translations
    and are none of them, each with the translation it stands for."""
    if not line or not listed:
        return ()
    text = _hide(line, listed)
    found = [f for wanted in dict.fromkeys(listed) for f in _found(text, wanted, names=True)]
    return tuple(Miss(f.start, line[f.start : f.stop], f.wanted) for f in _apart(found))


def corrected(line: str, found: Sequence[Miss]) -> str:
    """`line` with every miss in `found` replaced by the translation it stands for. A Latin miss
    that becomes Chinese, Japanese or Korean takes the spaces it stood between with it."""
    for miss in sorted(found, key=lambda m: m.start, reverse=True):
        start, stop = miss.start, miss.stop
        if is_cjk(miss.wanted) and not is_cjk(miss.wrong):
            if line[start - 1 : start] == " " and not _latin_at(line, start - 2):
                start -= 1
            if line[stop : stop + 1] == " " and not _latin_at(line, stop + 1):
                stop += 1
        line = line[:start] + miss.wanted + line[stop:]
    return line


def _latin_at(line: str, at: int) -> bool:
    """Whether `line` has a letter or digit of a spaced script at `at`."""
    return 0 <= at < len(line) and line[at].isalnum() and not is_cjk(line[at])


def misheard(term: str, said: re.Pattern[str], source: str) -> list[str]:
    """The stretches of `source` that look like `term` without being one of its spellings
    (`said`), the way speech recognition misspells a name. A short term is not looked for."""
    latin = not is_cjk(term)
    if len(term) < (MIN_HEARD_LATIN if latin else MIN_CJK):
        return []
    plain = source.replace("\n", " " if latin else "")
    text = said.sub(lambda m: _HIDDEN * len(m.group()), plain)
    return [plain[f.start : f.stop] for f in _apart(_found(text, term, names=False))]


def copied(line: str, term: str, said: re.Pattern[str], source: str, wanted: str) -> list[Miss]:
    """The places where the translated `line` kept, as the talk wrote it, a spelling of `term` or
    what speech recognition made of it (Waldo D for Waddle Dee), where the list wants `wanted`."""
    if not wanted or wanted.casefold() == term.casefold():
        return []
    heard = {m.group() for m in said.finditer(source.replace("\n", " "))}
    heard.update(misheard(term, said, source))
    found: list[Miss] = []
    for text in sorted(heard - {wanted}, key=len, reverse=True):
        for m in pattern(text).finditer(line):
            if all(m.end() <= f.start or m.start() >= f.stop for f in found):
                found.append(Miss(m.start(), m.group(), wanted))
    return found
