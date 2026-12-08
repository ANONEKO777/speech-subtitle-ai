from __future__ import annotations

import errno
import html
import itertools
import json
import os
import re
import time
import uuid
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Literal, NamedTuple, cast

from backend.core.jsontext import parse_json
from backend.core.languages import DEFAULT_CODE, UnknownLanguage, Wrap
from backend.core.languages import get as get_language
from backend.core.line_breaks import ASS_ZH_LINE_COLUMNS, window_screens, wrap_line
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


_WINDOWS_DISK_FULL = frozenset({39, 112})


def is_disk_full(exc: OSError) -> bool:
    return exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) in _WINDOWS_DISK_FULL


def rename_with_retry(src: Path, dst: Path) -> None:
    """Rename a folder to a name that is free, waiting out a program that holds a file in it for a
    moment. Raises `OSError` when it cannot."""
    if dst.exists():
        raise FileExistsError(errno.EEXIST, f"cannot rename {src}: {dst} already exists")
    for delay in _REPLACE_DELAYS_S:
        try:
            os.rename(src, dst)
            return
        except PermissionError:
            time.sleep(delay)
    os.rename(src, dst)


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


def _json_bool(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise FormatError(f"{where} must be true or false")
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
        raw = parse_json(text.removeprefix("\ufeff"))
    except ValueError as exc:
        raise FormatError(f"{where}: invalid JSON ({exc})") from exc
    return _json_object(raw, where)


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
    screens its translation goes on, as `window_screens` makes them for the player."""
    entries: list[dict[str, object]] = []
    for cue in _check_unique_ids(list(cues)):
        entry = {**_cue_json(cue), "en": cue.src}
        if screen:
            parts = window_screens(cue, wrap, screen.line_columns)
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
    """`active_lang`, `parked`, `source_lang`, `keep_script` and `recognition` are written only
    when the project has left the default, so a project that never did reads the same as before
    they existed."""
    doc: dict[str, object] = {
        "schema_version": project.schema_version,
        "video_path": project.video_path,
        "steps": _render_steps(project.steps),
    }
    if project.active_lang != DEFAULT_CODE:
        doc["active_lang"] = project.active_lang
    if project.source_lang != DEFAULT_SOURCE:
        doc["source_lang"] = project.source_lang
    if project.keep_script:
        doc["keep_script"] = True
    if project.recognition:
        doc["recognition"] = project.recognition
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
        optional={"active_lang", "parked", "source_lang", "keep_script", "recognition"},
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
            _json_bool(doc.get("keep_script", False), "keep_script"),
            _json_int(doc.get("recognition", 0), "recognition"),
        )
    except ValueError as exc:
        raise FormatError(f"project.json: {exc}") from exc
