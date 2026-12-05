"""Where a translation breaks: into the lines of a subtitle file and, for a target with a
`Screen`, into the timed screens a long cue is shown as."""

from __future__ import annotations

import bisect
import functools
import itertools
import re
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from typing import NamedTuple

from backend.core.languages import Wrap
from backend.core.model import Cue
from backend.core.target_routes import Screen
from backend.core.thai_words import word_ends

ASS_ZH_LINE_COLUMNS = 40
_EXTRA_LINES = 3
_NARROW = ("N", "Na", "A")
SCREEN_LINES = 2
MIN_SCREEN_MS = 1000
"""A cue is not cut into screens that would each stay up for less than this."""
SCREEN_RULES = 2
"""Goes up when `to_screens` cuts the same cues differently, so that cached files are made again."""
_SENTENCE_BREAKS = ".!?…"
_CLAUSE_BREAKS = ",;:"
_THAI_LEADING_VOWELS = "เแโใไ"
_THAI_FOLLOWERS = "ๆฯ"
"""The marks that repeat or cut short the word before them, also across a space."""
_SPACE_BEFORE_FOLLOWER = re.compile(rf" +(?=[{_THAI_FOLLOWERS}])")
_CLOSING_PUNCTUATION = ("Po", "Pe", "Pf")
_ASS_OPENERS = "(（[【「『《〈“‘"
_ASS_CLOSERS = "，。？！、；：)）]】」』》〉”’…"
_ASS_CLAUSE_END = "，。？！、；："


@functools.cache
def _columns(char: str) -> int:
    """Display columns: a full-width character is two, a combining mark none."""
    if unicodedata.category(char) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(char) in "WF" else 1


def _in_a_word(char: str) -> bool:
    """A letter or digit of a script written in words (Latin, Cyrillic, Greek). A Thai, kana or
    ideograph character is not: those scripts do not mark word ends with spaces."""
    return char.isalnum() and unicodedata.east_asian_width(char) in _NARROW and not _is_thai(char)


def _is_thai(char: str) -> bool:
    return "฀" <= char <= "๿"


def _can_break(before: str, after: str, wrap: Wrap) -> bool:
    """Whether a line may end with `before` and the next begin with `after`."""
    if before in _ASS_OPENERS or before == "\\" or after in _ASS_CLOSERS:
        return False
    match wrap:
        case Wrap.SPACES:
            return before.isspace() and not after.isspace()
        case Wrap.THAI:
            if before.isspace():
                return not after.isspace()
            if _in_a_word(before) and _in_a_word(after):
                return False
            if before in _THAI_LEADING_VOWELS:
                return False
            return after in _THAI_LEADING_VOWELS or "ก" <= after <= "ฮ" or not _is_thai(after)
        case Wrap.CJK:
            return not (_in_a_word(before) and _in_a_word(after))


def _cuts(
    line: str, limit: int, parts: int, wrap: Wrap, may_end: Callable[[int], bool]
) -> list[int]:
    """Up to `parts - 1` break indexes that split `line` into `parts` lines of at most `limit`
    columns, each at a break `may_end` allows. A break prefers the end of a clause (a space,
    in Thai) that is not too close to the line start, then the point nearest an even split."""
    ends = list(itertools.accumulate(_columns(c) for c in line))
    total = ends[-1]
    clause_end = _ASS_CLAUSE_END + (" " if wrap is Wrap.THAI else "")
    cuts: list[int] = []
    start_col = 0
    for k in range(1, parts):
        ideal = start_col + (total - start_col) / (parts - k + 1)
        found: list[tuple[float, int, bool]] = []
        for i in range(cuts[-1] + 1 if cuts else 1, len(line)):
            col = ends[i - 1]
            if col - start_col > limit:
                break
            if total - col <= limit * (parts - k) and may_end(i):
                clause = line[i - 1] in clause_end and col - start_col >= limit // 4
                found.append((abs(col - ideal), i, clause))
        if not found:
            break
        near = [f for f in found if f[2] and f[0] <= limit // 2] or found
        cuts.append(min(near)[1])
        start_col = ends[cuts[-1] - 1]
    return cuts


def wrap_line(line: str, wrap: Wrap = Wrap.CJK, limit: int = ASS_ZH_LINE_COLUMNS) -> list[str]:
    """Split one long line into as few parts as fit `limit` display columns, where `wrap` says
    where a break may go. It never splits a word of a spaced script or a Thai grapheme cluster and
    never starts a line with closing punctuation. A line with no room to break is returned
    whole. Joining the parts gives `line`."""
    return _wrap(line, wrap, limit, lambda i: _can_break(line[i - 1], line[i], wrap))


def _wrap(line: str, wrap: Wrap, limit: int, may_end: Callable[[int], bool]) -> list[str]:
    """`wrap_line` with the places a line may end given by `may_end`."""
    total = sum(_columns(c) for c in line)
    if total <= limit:
        return [line]
    least = -(-total // limit)
    cuts: list[int] = []
    for parts in range(least, least + _EXTRA_LINES + 1):
        cuts = _cuts(line, limit, parts, wrap, may_end)
        if len(cuts) == parts - 1:
            break
    else:
        cuts = _cuts(line, limit, least, wrap, may_end)
    bounds = [0, *cuts, len(line)]
    return [line[a:b] for a, b in itertools.pairwise(bounds)]


def _width(text: str) -> int:
    return sum(_columns(c) for c in text)


class _Said(NamedTuple):
    """A translation, or a stretch of one, and the places a line of it may end: the index each next
    line would start at, in order. A newline in the text is a line break a person made, and a line
    ends there."""

    text: str
    breaks: tuple[int, ...]

    def stretch(self, start: int, end: int) -> _Said:
        raw = self.text[start:end]
        first = start + len(raw) - len(raw.lstrip())
        text = raw.strip()
        low = bisect.bisect_right(self.breaks, first)
        high = bisect.bisect_left(self.breaks, first + len(text))
        return _Said(text, tuple(at - first for at in self.breaks[low:high]))


def _follows_on(text: str, start: int) -> bool:
    """Whether a Thai line that begins at `start` would begin with what belongs to the word before:
    a repeat or short-form mark, or punctuation written against it."""
    at = start
    while at < len(text) and text[at] == " ":
        at += 1
    if text[at : at + 1] and text[at] in _THAI_FOLLOWERS:
        return True
    return (
        not text[start - 1].isspace() and unicodedata.category(text[start]) in _CLOSING_PUNCTUATION
    )


def _thai_breaks(text: str, letters: list[int], limit: int) -> list[int]:
    """Of the places in `letters`, where the letters allow a line to end, those that split no word
    and part no mark from its word. A stretch with none of those that is wider than a line, and any
    stretch on a computer without a Thai dictionary, is broken where the letters allow."""
    own = [i for i in letters if text[i - 1] == "\n" or not _follows_on(text, i)]
    ends = word_ends(text)
    if ends is None:
        return own
    words = [i for i in own if text[i - 1].isspace() or i in ends]
    inside = [
        i
        for start, end in itertools.pairwise((0, *words, len(text)))
        if _width(text[start:end].strip()) > limit
        for i in own
        if start < i < end
    ]
    return sorted((*words, *inside))


def _said(text: str, wrap: Wrap, limit: int) -> _Said:
    breaks = [
        i
        for i in range(1, len(text))
        if text[i - 1] == "\n" or (text[i] != "\n" and _can_break(text[i - 1], text[i], wrap))
    ]
    if wrap is Wrap.THAI:
        breaks = _thai_breaks(text, breaks, limit)
    return _Said(text, tuple(breaks))


def _wide_parts(said: _Said, limit: int) -> dict[int, int]:
    """The parts between two breaks that are wider than a line, such as a long address: where each
    starts, and where it ends."""
    return {
        start: end
        for start, end in itertools.pairwise((0, *said.breaks, len(said.text)))
        # a character takes two columns at the most
        if end - start > limit // 2 and _width(said.text[start:end].strip()) > limit
    }


def _filled(said: _Said, limit: int) -> list[str]:
    """Lines that each take all the parts they hold."""
    lines: list[str] = []
    start = 0
    for at, end in itertools.pairwise((0, *said.breaks, len(said.text))):
        if at > start and _width(said.text[start:end].strip()) > limit:
            lines.append(said.text[start:at].strip())
            start = at
    return [*lines, said.text[start:].strip()]


def _wrapped(said: _Said, wrap: Wrap, limit: int) -> list[str]:
    """The lines of a stretch whose parts all fit a line."""
    lines = [line.strip() for line in _wrap(said.text, wrap, limit, set(said.breaks).__contains__)]
    # `wrap_line` gives up on a long stretch of wide parts and leaves one line with the rest
    if _width(said.text) > SCREEN_LINES * limit and any(_width(line) > limit for line in lines):
        return _filled(said, limit)
    return lines


def _screen_lines(said: _Said, wrap: Wrap, limit: int) -> list[str]:
    """`said` as lines of at most `limit` columns, with a person's own line breaks kept. A part
    with no place to break that is wider than that has a line to itself."""
    if "\n" not in said.text:
        return _broken_lines(said, wrap, limit)
    ends = list(itertools.accumulate(len(line) + 1 for line in said.text.split("\n")))
    return [
        line
        for start, end in itertools.pairwise((0, *ends))
        for line in _broken_lines(said.stretch(start, end - 1), wrap, limit)
    ]


def _broken_lines(said: _Said, wrap: Wrap, limit: int) -> list[str]:
    lines: list[str] = []
    done = 0
    for start, end in _wide_parts(said, limit).items():
        lines += _wrapped(said.stretch(done, start), wrap, limit)
        lines.append(said.text[start:end].strip())
        done = end
    lines += _wrapped(said.stretch(done, len(said.text)), wrap, limit)
    return [line for line in lines if line]


class _Shown(NamedTuple):
    """One screen of a translation: its text as it stands there, and that text as lines."""

    text: str
    lines: list[str]


def _shown(said: _Said, wrap: Wrap, limit: int) -> _Shown:
    return _Shown(said.text, _screen_lines(said, wrap, limit))


def _is_screen(said: _Said, wrap: Wrap, limit: int) -> bool:
    """Whether `said` goes on one screen: two lines, none wider than `limit` unless it cannot be
    broken."""
    lines = _screen_lines(said, wrap, limit)
    if len(lines) > SCREEN_LINES:
        return False
    if all(_width(line) <= limit for line in lines):
        return True
    wide = {said.text[start:end].strip() for start, end in _wide_parts(said, limit).items()}
    return all(_width(line) <= limit or line in wide for line in lines)


def _screen_break_cost(text: str, end: int, wrap: Wrap) -> float:
    """How bad it is to end a screen at `end` of `text`, on the scale of `_screen_spans`: a screen
    that ends a sentence or at a person's line break costs nothing, and one that ends in the middle
    of a Thai phrase, where there is no space, costs the most."""
    at = end
    while at and text[at - 1].isspace():
        at -= 1
    last = text[at - 1 : at]
    if "\n" in text[at:end] or (last and last in _SENTENCE_BREAKS):
        return 0.0
    if last and last in _CLAUSE_BREAKS:
        return 0.15
    if wrap is Wrap.THAI:
        return 0.15 if at < end else 1.0
    return 0.4


class _Screens:
    """The stretches of a translation that can stand on one screen, each worked out when the search
    first asks for it and then kept. A screen starts at 0 or at a break and ends at a later one."""

    def __init__(self, said: _Said, wrap: Wrap, limit: int) -> None:
        text = said.text
        self._said, self._text, self._wrap, self._limit = said, text, wrap, limit
        self._ends = (*said.breaks, len(text))
        self._index = {start: number for number, start in enumerate((0, *said.breaks))}
        self._columns = list(itertools.accumulate(map(_columns, text), initial=0))
        # neither a newline nor what a wide part has beyond one line fills the two lines
        beyond = {a: _width(text[a:b].strip()) - limit for a, b in _wide_parts(said, limit).items()}
        for a, b in itertools.pairwise((0, *self._ends)):
            if found := text.count("\n", a, b):
                beyond[a] = beyond.get(a, 0) + found
        parts = (beyond.get(start, 0) for start in (0, *said.breaks))
        self._excused = list(itertools.accumulate(parts, initial=0))
        self._fits: dict[tuple[int, int], bool] = {}

    def _ink(self, start: int, end: int) -> tuple[int, int]:
        """Where the text between two breaks begins and ends without the spaces around it."""
        while start < end and self._text[start].isspace():
            start += 1
        while end > start and self._text[end - 1].isspace():
            end -= 1
        return start, end

    def after(self, start: int, *, last: bool) -> Iterator[tuple[int, int]]:
        """The ends a screen from `start` may have, each with the width of that screen, as long as
        two lines may hold it. The `last` screen ends where the translation does."""
        final = len(self._ends) - 1
        for number in (final,) if last else range(self._index[start], final):
            head, tail = self._ink(start, self._ends[number])
            width = self._columns[tail] - self._columns[head]
            excused = self._excused[number + 1] - self._excused[self._index[start]]
            if width - excused > SCREEN_LINES * self._limit:
                return
            yield self._ends[number], width

    def fits(self, start: int, end: int) -> bool:
        if (known := self._fits.get((start, end))) is None:
            head, tail = self._ink(start, end)
            one_line = (
                self._columns[tail] - self._columns[head] <= self._limit
                and "\n" not in self._text[head:tail]
            )
            known = head < tail and (
                one_line or _is_screen(self._said.stretch(start, end), self._wrap, self._limit)
            )
            self._fits[start, end] = known
        return known


def _screen_spans(said: _Said, wrap: Wrap, limit: int, most: int) -> list[tuple[int, int]] | None:
    """`said` cut into the fewest screens, `most` at the most, that each fit two lines of `limit`
    columns. Among the cuts into that many, the one with screens of about one width that end where a
    sentence or a clause ends. None when no cut fits."""
    text = said.text
    total = _width(text)
    least = max(2, -(-(total - text.count("\n")) // (SCREEN_LINES * limit)))
    if least > most:
        return None
    screens = _Screens(said, wrap, limit)
    costs = {end: _screen_break_cost(text, end, wrap) for end in said.breaks}
    for count in range(least, min(most, len(said.breaks) + 1) + 1):
        best: dict[int, tuple[float, tuple[int, ...]]] = {0: (0.0, ())}
        for number in range(count):
            reached: dict[int, tuple[float, tuple[int, ...]]] = {}
            for start, (cost, cuts) in best.items():
                for end, width in screens.after(start, last=number + 1 == count):
                    here = cost + ((width - total / count) / limit) ** 2 + costs.get(end, 0.0)
                    better = end not in reached or reached[end][0] > here
                    if better and screens.fits(start, end):
                        reached[end] = (here, (*cuts, end))
            best = reached
        if len(text) in best:
            return list(itertools.pairwise((0, *best[len(text)][1])))
    return None


def _crowded(said: _Said, wrap: Wrap, limit: int, count: int) -> list[_Shown]:
    """For a cue whose time cannot hold enough screens of two lines: its lines shared among `count`
    screens, with as few on a screen as that allows, so that more than two stand there."""
    text = said.text
    lines = _screen_lines(said, wrap, limit)
    count = min(count, len(lines))
    most = -(-len(lines) // count)
    spans: list[tuple[int, int]] = []
    for line in lines:
        start = text.index(line, spans[-1][1] if spans else 0)
        spans.append((start, start + len(line)))
    total = _width(text)
    best: dict[int, tuple[float, tuple[int, ...]]] = {0: (0.0, ())}
    for number in range(count):
        reached: dict[int, tuple[float, tuple[int, ...]]] = {}
        for first, (cost, cuts) in best.items():
            for last in range(first + 1, min(first + most, len(lines)) + 1):
                if (last == len(lines)) != (number + 1 == count):
                    continue
                width = _width(text[spans[first][0] : spans[last - 1][1]])
                here = cost + ((width - total / count) / limit) ** 2
                if last < len(lines):
                    here += _screen_break_cost(text, spans[last][0], wrap)
                if last not in reached or reached[last][0] > here:
                    reached[last] = (here, (*cuts, last))
        best = reached
    return [
        _Shown(text[spans[first][0] : spans[last - 1][1]], lines[first:last])
        for first, last in itertools.pairwise((0, *best[len(lines)][1]))
    ]


def _cut(said: _Said, wrap: Wrap, limit: int, most: int) -> list[_Shown]:
    """The screens a translation takes when its time holds `most` of them."""
    if said.text and not _is_screen(said, wrap, limit):
        if spans := _screen_spans(said, wrap, limit, most):
            return [_shown(said.stretch(start, end), wrap, limit) for start, end in spans]
        if most > 1:
            return _crowded(said, wrap, limit, most)
    return [_shown(said, wrap, limit)]


def _screen_starts(cue: Cue, screens: list[str]) -> list[int]:
    """When each screen of `cue` begins, and then when the cue ends. A screen stays up in
    proportion to its width and never for less than `MIN_SCREEN_MS`."""
    widths = list(itertools.accumulate(map(_width, screens)))
    span = cue.end_ms - cue.start_ms
    starts = [cue.start_ms]
    for number, width in enumerate(widths[:-1], start=1):
        at = cue.start_ms + round(span * width / widths[-1])
        at = max(at, starts[-1] + MIN_SCREEN_MS)
        starts.append(min(at, cue.end_ms - (len(screens) - number) * MIN_SCREEN_MS))
    return [*starts, cue.end_ms]


def _screens_of(cue: Cue, wrap: Wrap, limit: int, *, broken: bool) -> list[Cue]:
    """The screens the translation of `cue` takes, each with its share of the cue's time. With
    `broken` the text of each is broken into its lines, else it is the stretch of the translation
    the screen shows, with only a person's line breaks."""
    most = (cue.end_ms - cue.start_ms) // MIN_SCREEN_MS
    screens = _cut(_said(cue.zh, wrap, limit), wrap, limit, most)
    times = itertools.pairwise(_screen_starts(cue, [screen.text for screen in screens]))
    return [
        replace(cue, start_ms=start, end_ms=end, zh="\n".join(s.lines) if broken else s.text)
        for s, (start, end) in zip(screens, times, strict=True)
    ]


def window_screens(cue: Cue, wrap: Wrap, limit: int) -> list[Cue]:
    """The screens of `cue` as the player shows them. Their lines are broken as in the exported
    files, except Thai: the window wraps the text of a Thai screen itself, with its own dictionary,
    so only a person's line breaks are in it, and a space before a repeat mark is made one the
    window does not wrap at."""
    if wrap is not Wrap.THAI:
        return _screens_of(cue, wrap, limit, broken=True)
    return [
        replace(part, zh=_SPACE_BEFORE_FOLLOWER.sub("\u00a0", part.zh))
        for part in _screens_of(cue, wrap, limit, broken=False)
    ]


def to_screens(cues: Iterable[Cue], wrap: Wrap, screen: Screen | None) -> list[Cue]:
    """The cues as their translation goes on screen. Without a `screen` they are `cues` as they
    are. With one, each translation is broken into lines, and a cue that needs more than two is
    shown as several cues that share its time and its source text. A cue whose time cannot hold
    that many has more than two lines on a screen. The result is numbered from 1, so it is for
    files and pictures only, never for a project."""
    if screen is None:
        return list(cues)
    shown = [
        part for cue in cues for part in _screens_of(cue, wrap, screen.line_columns, broken=True)
    ]
    return [replace(cue, id=number) for number, cue in enumerate(shown, start=1)]
