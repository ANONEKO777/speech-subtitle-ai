from __future__ import annotations

import bisect
import functools
import html
import itertools
import json
import os
import re
import time
import unicodedata
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Literal, NamedTuple, cast

from backend.core.languages import DEFAULT_CODE, UnknownLanguage, Wrap
from backend.core.languages import get as get_language
from backend.core.model import (
    DEFAULT_SOURCE,
    Cue,
    FormatError,
    Project,
    Step,
    StepState,
    StepStatus,
)
from backend.core.source_langs import UnknownSource, get_source
from backend.core.target_routes import Screen
from backend.core.thai_words import word_ends

MonoLang = Literal["en", "zh"]
RenderLang = Literal["en", "zh", "bilingual"]

SUBS_SCHEMA_VERSION = 1

_REPLACE_DELAYS_S = (0.02, 0.04, 0.08, 0.16, 0.32)

_TIMING = re.compile(
    r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})(?:\s.*)?"
)
_ASS_TIME = re.compile(r"(\d+):(\d{2}):(\d{2})\.(\d{2})")
_VTT_TAG = re.compile(
    r"</(?:c|i|b|u|ruby|rt|v|lang)>"
    r"|<(?:c|i|b|u|ruby|rt)(?:\.[^\s.>]+)*>"
    r"|<(?:v|lang)(?:\.[^\s.>]+)*(?:[ \t][^>]*)?>"
    r"|<(?:\d+:)?\d{2}:\d{2}\.\d{3}>"
)
_HTML_CHAR_REF = re.compile(r"&(?:#\d+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);")
_LINE_BREAK = re.compile(r"\r\n|[\r\n]")
_ASS_JOINER = "⁠"
_ASS_BACKSLASH_HAZARD = re.compile(rf"\\(?=[Nnh{_ASS_JOINER}])")
_ASS_TOKEN = re.compile(rf"\\N|\\n|\\\{{|\\\}}|\\{_ASS_JOINER}|\{{[^}}]*\}}")
_ASS_EN_MARK = "{\\rEn}"
_ASS_SOFT_BREAK = "\\N{\\q0}"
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

_ASS_STYLE_FIELDS = (
    "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
    "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
    "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"
)
_ASS_STYLE_TAIL = (
    "&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2.5,0,2,60,60,40,1"
)
_ASS_HEADER = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: {_ASS_STYLE_FIELDS}
Style: Zh,Microsoft JhengHei,56,{_ASS_STYLE_TAIL}
Style: En,Arial,40,{_ASS_STYLE_TAIL}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def read_text_file(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FormatError(f"{path}: not valid UTF-8 ({exc.reason} at byte {exc.start})") from exc


def read_text_during_replace(path: Path) -> str:
    """The UTF-8 text of a file that `write_text_file` may be replacing at this moment. Windows
    refuses to open it for that moment, so a refused read is tried again."""
    for delay in _REPLACE_DELAYS_S:
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            time.sleep(delay)
    return path.read_text(encoding="utf-8")


def _write_refused(exc: PermissionError, target: Path, message: str) -> PermissionError:
    """`message` for a write of `target` that the system refused. The locked-file notice takes the
    file it names from `filename2`, which `str()` leaves out while `filename` is empty."""
    refused = PermissionError(exc.errno, message)
    refused.filename2 = str(target)
    return refused


def _replace_with_retry(src: Path, dst: Path) -> None:
    for delay in (*_REPLACE_DELAYS_S, None):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            if dst.is_dir():
                why = "it is a folder"
            elif dst.exists() and not os.access(dst, os.W_OK):
                why = "it is read-only"
            elif delay is None:
                why = "it is open in another program"
            else:
                time.sleep(delay)
                continue
            raise _write_refused(exc, dst, f"cannot replace {dst}: {why}") from exc


def write_text_file(path: Path, text: str) -> None:
    try:
        data = text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise FormatError(f"{path}: text is not valid UTF-8 ({exc.reason})") from exc
    write_bytes_file(path, data)


def write_bytes_file(path: Path, data: bytes) -> None:
    """Replace `path` by `data` in one step: written beside it under a name of its own, flushed
    to the disk, then renamed over it."""
    tmp = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o666)
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            exc.errno, f"cannot write {path}: the folder {path.parent} does not exist"
        ) from exc
    except PermissionError as exc:
        raise _write_refused(exc, path, f"cannot write {path}: {exc.strerror}") from exc
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _replace_with_retry(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _lines(text: str) -> list[str]:
    return text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _cue_text(cue: Cue, lang: RenderLang) -> str:
    if lang == "en":
        return cue.src
    if lang == "zh":
        return cue.zh
    return "\n".join(part for part in (cue.zh, cue.src) if part)


def _timestamp(ms: int, sep: str) -> str:
    hours, rest = divmod(ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    seconds, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}{sep}{millis:03d}"


def _timing_ms(match: re.Match[str], offset: int) -> int:
    hours, minutes, seconds, millis = match.group(offset, offset + 1, offset + 2, offset + 3)
    if int(minutes) >= 60 or int(seconds) >= 60:
        raise ValueError("minutes and seconds must be below 60")
    return ((int(hours or 0) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(millis)


def _check_unique_ids(cues: list[Cue]) -> list[Cue]:
    seen: set[int] = set()
    for cue in cues:
        if cue.id in seen:
            raise FormatError(f"duplicate cue id {cue.id}")
        seen.add(cue.id)
    return cues


class _RawCue(NamedTuple):
    lineno: int
    ident: str
    start_ms: int
    end_ms: int
    src: str
    zh: str


def _build_cues(rows: list[_RawCue]) -> list[Cue]:
    explicit = [
        int(row.ident) if row.ident.isascii() and row.ident.isdigit() else None for row in rows
    ]
    taken = {i for i in explicit if i is not None}
    free = (n for n in itertools.count(1) if n not in taken)
    cues: list[Cue] = []
    for row, cue_id in zip(rows, explicit, strict=True):
        try:
            cues.append(
                Cue(
                    next(free) if cue_id is None else cue_id,
                    row.start_ms,
                    row.end_ms,
                    row.src,
                    row.zh,
                )
            )
        except ValueError as exc:
            raise FormatError(f"line {row.lineno}: {exc}") from exc
    return _check_unique_ids(cues)


def _blocks(lines: list[str]) -> Iterable[tuple[int, list[str]]]:
    start = 0
    block: list[str] = []
    for index, line in enumerate(lines):
        if line.strip():
            if not block:
                start = index + 1
            block.append(line.strip())
        elif block:
            yield start, block
            block = []
    if block:
        yield start, block


def _parse_timed_blocks(
    blocks: Iterable[tuple[int, list[str]]], lang: MonoLang, *, vtt: bool
) -> list[Cue]:
    rows: list[_RawCue] = []
    for lineno, block in blocks:
        head = 0 if "-->" in block[0] else 1
        match = _TIMING.fullmatch(block[head]) if head < len(block) else None
        if match is None:
            raise FormatError(
                f"line {lineno}: expected a timing line like 00:00:01,000 --> 00:00:02,000"
            )
        body = block[head + 1 :]
        if vtt:
            body = [part for line in body for part in _vtt_unescape(line)]
        text = "\n".join(body)
        try:
            start_ms, end_ms = _timing_ms(match, 1), _timing_ms(match, 5)
        except ValueError as exc:
            raise FormatError(f"line {lineno}: {exc}") from exc
        rows.append(
            _RawCue(
                lineno,
                block[0] if head else "",
                start_ms,
                end_ms,
                text if lang == "en" else "",
                text if lang == "zh" else "",
            )
        )
    return _build_cues(rows)


def render_srt(cues: Iterable[Cue], lang: RenderLang) -> str:
    return "".join(
        f"{cue.id}\n{_timestamp(cue.start_ms, ',')} --> {_timestamp(cue.end_ms, ',')}\n"
        f"{_cue_text(cue, lang)}\n\n"
        for cue in _check_unique_ids(list(cues))
    ).removesuffix("\n")


def parse_srt(text: str, lang: MonoLang) -> list[Cue]:
    return _parse_timed_blocks(_blocks(_lines(text)), lang, vtt=False)


def _vtt_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _vtt_unescape(line: str) -> list[str]:
    untagged = _VTT_TAG.sub("", line)
    decoded = _HTML_CHAR_REF.sub(lambda ref: html.unescape(ref.group()), untagged)
    return [part for part in map(str.strip, _LINE_BREAK.split(decoded)) if part]


def render_vtt(cues: Iterable[Cue], lang: RenderLang) -> str:
    body = "".join(
        f"{cue.id}\n{_timestamp(cue.start_ms, '.')} --> {_timestamp(cue.end_ms, '.')}\n"
        f"{_vtt_escape(_cue_text(cue, lang))}\n\n"
        for cue in _check_unique_ids(list(cues))
    )
    return "WEBVTT\n\n" + body.removesuffix("\n") if body else "WEBVTT\n"


def parse_vtt(text: str, lang: MonoLang) -> list[Cue]:
    blocks = iter(_blocks(_lines(text)))
    header = next(blocks, None)
    if header is None or not re.match(r"WEBVTT(?:[ \t]|$)", header[1][0]):
        raise FormatError("line 1: a WebVTT file must start with WEBVTT")
    cue_blocks = (
        b for b in blocks if b[1][0].split(maxsplit=1)[0] not in ("NOTE", "STYLE", "REGION")
    )
    return _parse_timed_blocks(cue_blocks, lang, vtt=True)


def _ass_time(ms: int) -> str:
    centis = (ms + 5) // 10
    hours, rest = divmod(centis, 360_000)
    minutes, rest = divmod(rest, 6000)
    seconds, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centis:02d}"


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


def _ass_zh(text: str, wrap: Wrap, limit: int) -> str:
    return _ASS_SOFT_BREAK.join(_ass_escape(part) for part in wrap_line(text, wrap, limit))


def _ass_escape(text: str) -> str:
    text = _ASS_BACKSLASH_HAZARD.sub(lambda m: m.group() + _ASS_JOINER, text)
    return text.replace("{", "\\{").replace("}", "\\}").replace("\n", "\\N")


def _line_columns(screen: Screen | None) -> int:
    return screen.line_columns if screen else ASS_ZH_LINE_COLUMNS


def render_ass(cues: Iterable[Cue], wrap: Wrap = Wrap.CJK, screen: Screen | None = None) -> str:
    """The bilingual ASS file. `screen` gives the width of a translated line and its font; the cues
    are those `to_screens` made with it."""
    limit = _line_columns(screen)
    events: list[str] = []
    for cue in _check_unique_ids(list(cues)):
        lines = (_ass_zh(line, wrap, limit) for line in cue.zh.split("\n"))
        zh = "\\N".join(lines) + "\\N" if cue.zh else ""
        text = f"{zh}{_ASS_EN_MARK}{_ass_escape(cue.src)}"
        start, end = _ass_time(cue.start_ms), _ass_time(cue.end_ms)
        events.append(f"Dialogue: 0,{start},{end},Zh,{cue.id},0,0,0,,{text}\n")
    header = _ASS_HEADER
    if screen and screen.fonts:
        header = header.replace("Style: Zh,Microsoft JhengHei,", f"Style: Zh,{screen.fonts[0]},")
    return header + "".join(events)


BurnMode = Literal["en", "zh", "both"]
_BURN_RES = (1280, 720)


def render_burn_ass(
    cues: Iterable[Cue],
    wrap: Wrap,
    *,
    mode: BurnMode,
    zh_first: bool,
    size_ratio: float,
    color: str,
    source_font: str = "Arial",
    target_font: str = "Microsoft JhengHei",
    screen: Screen | None = None,
) -> str:
    """ASS for burning into a video: `mode` picks the lines, `size_ratio` is the font height as a
    share of the picture height, `color` is `#rrggbb`, `source_font` the family of the spoken
    language's line and `target_font` that of the translation. A bilingual cue is one block."""
    limit = _line_columns(screen)
    height = _BURN_RES[1]
    rgb = color.removeprefix("#")
    primary = f"&H00{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}".upper()
    size = round(size_ratio * height, 1)
    margin = round(height * 0.05)
    tail = (
        f"{primary},&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2.5,0,2,40,40,{margin},1"
    )
    events: list[str] = []
    for cue in _check_unique_ids(list(cues)):
        zh = "\\N".join(_ass_zh(line, wrap, limit) for line in cue.zh.split("\n")) if cue.zh else ""
        en = _ass_escape(cue.src)
        order = [("Zh", zh), ("En", en)] if zh_first else [("En", en), ("Zh", zh)]
        parts = [(style, text) for style, text in order if text and _shows(mode, style)]
        if not parts:
            continue
        text = "\\N".join(f"{{\\r{style}}}{text}" for style, text in parts)
        start, end = _ass_time(cue.start_ms), _ass_time(cue.end_ms)
        events.append(f"Dialogue: 0,{start},{end},{parts[0][0]},{cue.id},0,0,0,,{text}\n")
    header = (
        f"[Script Info]\nScriptType: v4.00+\nPlayResX: {_BURN_RES[0]}\nPlayResY: {height}\n"
        "WrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        f"[V4+ Styles]\nFormat: {_ASS_STYLE_FIELDS}\n"
        f"Style: Zh,{target_font},{size},{tail}\n"
        f"Style: En,{source_font},{size},{tail}\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    return header + "".join(events)


def _shows(mode: BurnMode, style: str) -> bool:
    return mode == "both" or (mode == "en") == (style == "En")


def _ass_unescape(text: str) -> str:
    def decode(match: re.Match[str]) -> str:
        token = match.group()
        return {
            "\\N": "\n",
            "\\n": "\n",
            "\\{": "{",
            "\\}": "}",
            "\\" + _ASS_JOINER: "\\",
        }.get(token, "")

    text = text.replace(_ASS_SOFT_BREAK, "")
    lines = (line.strip() for line in _ASS_TOKEN.sub(decode, text).split("\n"))
    return "\n".join(line for line in lines if line)


def _ass_ms(lineno: int, value: str) -> int:
    match = _ASS_TIME.fullmatch(value.strip())
    if match is None or int(match.group(2)) >= 60 or int(match.group(3)) >= 60:
        raise FormatError(f"line {lineno}: bad ASS time {value!r}")
    hours, minutes, seconds, centis = (int(g) for g in match.groups())
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + centis * 10


def parse_ass(text: str) -> list[Cue]:
    rows: list[_RawCue] = []
    section = ""
    columns: dict[str, int] | None = None
    for lineno, raw in enumerate(_lines(text), start=1):
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line
        elif section != "[Events]":
            continue
        elif line.startswith("Format:"):
            names = [name.strip() for name in line.removeprefix("Format:").split(",")]
            columns = {name: index for index, name in enumerate(names)}
        elif line.startswith("Dialogue:"):
            if columns is None:
                raise FormatError(f"line {lineno}: Dialogue before an [Events] Format line")
            missing = {"Start", "End", "Text"} - columns.keys()
            if missing:
                raise FormatError(
                    f"line {lineno}: the [Events] Format line has no {sorted(missing)} column"
                )
            fields = line.removeprefix("Dialogue:").lstrip().split(",", len(columns) - 1)
            if len(fields) != len(columns):
                raise FormatError(f"line {lineno}: expected {len(columns)} Dialogue fields")
            before, mark, after = fields[columns["Text"]].partition(_ASS_EN_MARK)
            if not mark:
                raise FormatError(f"line {lineno}: not a bilingual file: no {_ASS_EN_MARK} marker")
            name = fields[columns["Name"]].strip() if "Name" in columns else ""
            rows.append(
                _RawCue(
                    lineno,
                    name,
                    _ass_ms(lineno, fields[columns["Start"]]),
                    _ass_ms(lineno, fields[columns["End"]]),
                    _ass_unescape(after),
                    _ass_unescape(before.removesuffix("\\N")),
                )
            )
    return _build_cues(rows)


def _json_object(value: object, where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise FormatError(f"{where} must be a JSON object")
    return {str(k): v for k, v in cast("dict[object, object]", value).items()}


def _json_list(value: object, where: str) -> list[object]:
    if not isinstance(value, list):
        raise FormatError(f"{where} must be a JSON array")
    return list(cast("list[object]", value))


def _json_int(value: object, where: str) -> int:
    if type(value) is not int:
        raise FormatError(f"{where} must be an integer, got {value!r}")
    return value


def _json_str(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise FormatError(f"{where} must be a string, got {value!r}")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise FormatError(f"{where} contains a lone surrogate at index {exc.start}") from exc
    return value


def _json_keys(
    obj: Mapping[str, object], keys: set[str], where: str, optional: set[str] | None = None
) -> None:
    if not keys <= set(obj) <= keys | (optional or set()):
        raise FormatError(f"{where} must have exactly the keys {sorted(keys)}, got {sorted(obj)}")


def _load_json(text: str, where: str) -> dict[str, object]:
    try:
        return _json_object(json.loads(text.removeprefix("\ufeff")), where)
    except json.JSONDecodeError as exc:
        raise FormatError(f"{where}: invalid JSON ({exc})") from exc


def _dump_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def _cue_json(cue: Cue) -> dict[str, object]:
    """English cues keep the layout the first release gave them, with the text under `en`. A cue
    of any other language has it under `src` and names its language."""
    head: dict[str, object] = {"id": cue.id, "start_ms": cue.start_ms, "end_ms": cue.end_ms}
    if cue.lang == DEFAULT_SOURCE:
        return {**head, "en": cue.src, "zh": cue.zh}
    return {**head, "src": cue.src, "zh": cue.zh, "lang": cue.lang}


def render_subs(cues: Iterable[Cue]) -> str:
    return _dump_json(
        {
            "schema_version": SUBS_SCHEMA_VERSION,
            "cues": [_cue_json(cue) for cue in _check_unique_ids(list(cues))],
        }
    )


def render_api_subs(
    cues: Iterable[Cue], wrap: Wrap = Wrap.CJK, screen: Screen | None = None
) -> str:
    """The cue JSON the HTTP API answers with. A cue of another language than English also carries
    its source text under `en`, because the UI reads that key. Temporary alias: P24 moves the UI to
    `src` and deletes it. The files on disk never have it. With a `screen`, each cue also lists the
    screens its translation goes on, for the player. Their lines are broken as in the exported
    files, except Thai: the window wraps the text of a Thai screen itself, with its own dictionary,
    so only a person's line breaks are in it, and a space before a repeat mark is made one the
    window does not wrap at."""
    entries: list[dict[str, object]] = []
    for cue in _check_unique_ids(list(cues)):
        entry = {**_cue_json(cue), "en": cue.src}
        if screen:
            parts = _screens_of(cue, wrap, screen.line_columns, broken=wrap is not Wrap.THAI)
            if wrap is Wrap.THAI:
                parts = [
                    replace(part, zh=_SPACE_BEFORE_FOLLOWER.sub("\u00a0", part.zh))
                    for part in parts
                ]
            entry["screens"] = [
                {"start_ms": part.start_ms, "end_ms": part.end_ms, "zh": part.zh} for part in parts
            ]
        entries.append(entry)
    return _dump_json({"schema_version": SUBS_SCHEMA_VERSION, "cues": entries})


def parse_subs(text: str) -> list[Cue]:
    doc = _load_json(text, "subs file")
    version = doc.get("schema_version")
    if version is None:
        raise FormatError("subs file has no schema_version")
    if type(version) is not int or version != SUBS_SCHEMA_VERSION:
        raise FormatError(f"unsupported subs schema_version {version!r}")
    _json_keys(doc, {"schema_version", "cues"}, "subs file")
    cues: list[Cue] = []
    for index, item in enumerate(_json_list(doc["cues"], "cues")):
        where = f"cues[{index}]"
        obj = _json_object(item, where)
        english = "en" in obj
        key = "en" if english else "src"
        _json_keys(
            obj,
            {"id", "start_ms", "end_ms", "zh", key},
            where,
            optional=set() if english else {"lang"},
        )
        if not english and "lang" not in obj:
            raise FormatError(f"{where} must have exactly the keys ['en'] or ['src', 'lang']")
        try:
            cues.append(
                Cue(
                    _json_int(obj["id"], f"{where}.id"),
                    _json_int(obj["start_ms"], f"{where}.start_ms"),
                    _json_int(obj["end_ms"], f"{where}.end_ms"),
                    _json_str(obj[key], f"{where}.{key}"),
                    _json_str(obj["zh"], f"{where}.zh"),
                    DEFAULT_SOURCE if english else _json_str(obj["lang"], f"{where}.lang"),
                )
            )
        except ValueError as exc:
            raise FormatError(f"{where}: {exc}") from exc
    return _check_unique_ids(cues)


def _render_steps(steps: Mapping[Step, StepState]) -> dict[str, object]:
    return {
        step.value: {
            "status": state.status.value,
            "updated_at_ms": state.updated_at_ms,
            "error": state.error,
            **({"key": state.key} if state.key is not None else {}),
            **({"degraded": True} if state.degraded else {}),
        }
        for step, state in steps.items()
    }


def render_project(project: Project) -> str:
    """`active_lang`, `parked` and `source_lang` are written only when the project has left the
    default language, so a project that never did reads the same as before they existed."""
    doc: dict[str, object] = {
        "schema_version": project.schema_version,
        "video_path": project.video_path,
        "steps": _render_steps(project.steps),
    }
    if project.active_lang != DEFAULT_CODE:
        doc["active_lang"] = project.active_lang
    if project.source_lang != DEFAULT_SOURCE:
        doc["source_lang"] = project.source_lang
    if project.parked:
        doc["parked"] = {lang: _render_steps(states) for lang, states in project.parked.items()}
    return _dump_json(doc)


def _parse_steps(raw: object, where: str) -> dict[Step, StepState]:
    raw_steps = _json_object(raw, where)
    unknown = raw_steps.keys() - {step.value for step in Step}
    if unknown:
        raise FormatError(f"{where} has unknown step names {sorted(unknown)}")
    steps: dict[Step, StepState] = {}
    for name, item in raw_steps.items():
        here = f"{where}.{name}"
        obj = _json_object(item, here)
        # `error_notices` was saved before this was released. It is accepted and dropped, because
        # an earlier build refuses a step key it does not know and then hides the whole project.
        optional = {"key", "degraded", "error_notices"}
        _json_keys(obj, {"status", "updated_at_ms", "error"}, here, optional=optional)
        updated, error, key = obj["updated_at_ms"], obj["error"], obj.get("key")
        try:
            steps[Step(name)] = StepState(
                StepStatus(_json_str(obj["status"], f"{here}.status")),
                None if updated is None else _json_int(updated, f"{here}.updated_at_ms"),
                None if error is None else _json_str(error, f"{here}.error"),
                None if key is None else _json_str(key, f"{here}.key"),
                obj.get("degraded") is True,
            )
        except ValueError as exc:
            raise FormatError(f"{here}: {exc}") from exc
    return steps


def _language(code: object, where: str) -> str:
    text = _json_str(code, where)
    try:
        return get_language(text).code
    except UnknownLanguage as exc:
        raise FormatError(f"{where}: {exc}") from exc


def _source(code: object) -> str:
    text = _json_str(code, "source_lang")
    try:
        return get_source(text).code
    except UnknownSource as exc:
        raise FormatError(f"source_lang: {exc}") from exc


def parse_project(text: str) -> Project:
    doc = Project.migrate(_load_json(text, "project.json"))
    _json_keys(
        doc,
        {"schema_version", "video_path", "steps"},
        "project.json",
        optional={"active_lang", "parked", "source_lang"},
    )
    steps = _parse_steps(doc["steps"], "steps")
    active = _language(doc.get("active_lang", DEFAULT_CODE), "active_lang")
    parked = {
        _language(lang, "parked"): _parse_steps(states, f"parked.{lang}")
        for lang, states in _json_object(doc.get("parked", {}), "parked").items()
    }
    try:
        return Project(
            _json_str(doc["video_path"], "video_path"),
            steps,
            _json_int(doc["schema_version"], "schema_version"),
            active,
            parked,
            _source(doc.get("source_lang", DEFAULT_SOURCE)),
        )
    except ValueError as exc:
        raise FormatError(f"project.json: {exc}") from exc
