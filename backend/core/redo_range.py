"""Recognising one part of a video again, when recognition left a hole in its subtitles.

The part is widened to whole cues (`expand`). It is cut into fixed chunks with no voice detection,
since a hole is most often speech that detection never passed on, and every chunk goes to the
engine and model the project's speech came from. A ja+en talk is cut as its first recognition cut
it, at every pause, since the engine writes one language for each piece it hears. Every stretch
those pieces leave out is cut into short fixed pieces, so detection still decides nothing that is
heard (`mixed_chunks`). The new words make new cues with the segmenter's
rules, which take the place of the part's cues in the cues as said and in every translation
(`Splice`). Each finished translation gets the new cues translated with their neighbours as
context. Every other cue keeps its text, translation, edits and timing, under the id its place in
time gives it now.

All changed files are built aside and swapped in at once (`redo_files`), and the files they
replace stay for one undo. Recognition that finds no words changes nothing. The summary is left
as it is.
"""

from __future__ import annotations

import json
import tempfile
import threading
import time
import wave
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

from backend.core import cue_edits, cue_failures, notices, project_folders, redo_files, term_fix
from backend.core import translate as translating
from backend.core.artifacts import parse_words, render_words
from backend.core.audio import wav_duration_ms
from backend.core.languages import LANGUAGES, Language
from backend.core.languages import get as get_language
from backend.core.model import Cue, FormatError, Project, Segment, Step, StepStatus, Word
from backend.core.notices import noticed
from backend.core.pipeline import (
    PROJECT_JSON,
    Cancelled,
    File,
    LlmSession,
    NoSpeechError,
    PipelineError,
    Ports,
    Progress,
    Settings,
    finished_languages,
    translate_draft,
    write_exports,
)
from backend.core.segmenter import to_cues, to_mixed_cues
from backend.core.source_langs import SourceLanguage, get_source
from backend.core.subtitle_io import (
    parse_project,
    parse_subs,
    read_text_file,
    render_srt,
    render_subs,
    write_text_file,
)
from backend.core.summarize import ENGLISH_SUMMARY_FILE
from backend.core.vad import PAUSE_MAX_MS, Chunk, VadParams
from backend.llm.ask import ChatFn
from backend.llm.client import Message

LEAD_MS = 1000
"""Audio heard before and after the part, for context. Its words are not kept."""
SHORTEST_MS = 1000
"""The shortest part that is recognised again, and the shortest audio sent to the engine."""
FILL_MS = 8000
"""In a ja+en talk, the longest piece over a stretch that has no pause piece. The engine writes one
language for each piece, and a piece this long holds about one sentence."""
CHUNK_MS = PAUSE_MAX_MS
OVERLAP_MS = VadParams().max_overlap_ms
_ASR_SHARE = 0.35
_WRITE_SHARE = 0.05


@dataclass(frozen=True, slots=True)
class Span:
    """A part of the video, `start_ms` up to `end_ms`."""

    start_ms: int
    end_ms: int

    def overlaps(self, cue: Cue) -> bool:
        return cue.start_ms < self.end_ms and cue.end_ms > self.start_ms


def expand(cues: Sequence[Cue], start_ms: int, end_ms: int) -> Span:
    """The part from `start_ms` to `end_ms`, widened to every cue it overlaps, so that no cue is
    cut in two. A part with no cues in it stays as it is."""
    span = Span(start_ms, end_ms)
    while True:
        held = [cue for cue in cues if span.overlaps(cue)]
        wider = Span(
            min([span.start_ms, *(c.start_ms for c in held)]),
            max([span.end_ms, *(c.end_ms for c in held)]),
        )
        if wider == span:
            return span
        span = wider


def chunks_for(span: Span, total_ms: int) -> list[Chunk]:
    """Chunks of equal length, at most `CHUNK_MS` and overlapping by `OVERLAP_MS`, over the part
    and `LEAD_MS` on each side of it, inside the audio."""
    start = max(0, span.start_ms - LEAD_MS)
    end = min(total_ms, span.end_ms + LEAD_MS)
    if end - start < SHORTEST_MS:
        return []
    return _even(start, end, CHUNK_MS)


def _even(start: int, end: int, longest: int) -> list[Chunk]:
    """Chunks of equal length, at most `longest` and overlapping by `OVERLAP_MS`, from `start` to
    `end`."""
    count = max(1, -(-(end - start - OVERLAP_MS) // (longest - OVERLAP_MS)))
    step = (end - start + (count - 1) * OVERLAP_MS) / count
    chunks: list[Chunk] = []
    for index in range(count):
        first = start + round(index * (step - OVERLAP_MS))
        last = end if index == count - 1 else first + round(step)
        chunks.append(Chunk(first, last))
    return chunks


def mixed_chunks(window: Chunk, pauses: Sequence[Chunk]) -> list[Chunk]:
    """The pieces of `window` for a ja+en talk: each piece of `pauses` (the audio cut at its
    pauses, `vad.split_at_pauses`) inside it, and each stretch between them cut by `_even` into
    pieces of at most `FILL_MS`, so that every moment of `window` is in a piece. A piece or a
    stretch under `SHORTEST_MS` goes to the piece before it, or the one after it at the start."""
    pieces: list[Chunk] = []
    at = window.start_ms

    def cover(end: int) -> None:
        nonlocal at
        if end - at >= SHORTEST_MS:
            pieces.extend(_even(at, end, FILL_MS))
        elif end > at and pieces:
            pieces[-1] = Chunk(pieces[-1].start_ms, end)
        else:
            return
        at = end

    for pause in sorted(pauses, key=lambda c: c.start_ms):
        start, end = max(pause.start_ms, at), min(pause.end_ms, window.end_ms)
        if end - start < SHORTEST_MS:
            continue
        cover(start)
        pieces.append(Chunk(at, end))
        at = end
    cover(window.end_ms)
    return pieces


def _pause_pieces(split: Callable[[Path], list[Chunk]], audio: Path, window: Chunk) -> list[Chunk]:
    """`split`, the voice detection of the project's speech, run on the audio of `window` alone,
    with its pieces timed from the start of `audio`."""
    with tempfile.TemporaryDirectory(prefix="redo-") as work:
        part = Path(work) / "part.wav"
        with wave.open(str(audio), "rb") as reader, wave.open(str(part), "wb") as writer:
            rate = reader.getframerate()
            writer.setparams(reader.getparams())
            reader.setpos(window.start_ms * rate // 1000)
            writer.writeframes(reader.readframes(window.duration_ms * rate // 1000))
        found = split(part)
    shift = window.start_ms
    return [Chunk(shift + c.start_ms, shift + c.end_ms) for c in found]


def words_in(words: Sequence[Word], span: Span) -> list[Word]:
    """The words whose middle is in the part, cut to it, in time order."""
    kept = [w for w in words if span.start_ms <= (w.start_ms + w.end_ms) // 2 < span.end_ms]
    return sorted(
        (
            replace(
                w,
                start_ms=max(w.start_ms, span.start_ms),
                end_ms=max(min(w.end_ms, span.end_ms), max(w.start_ms, span.start_ms)),
            )
            for w in kept
        ),
        key=lambda w: w.start_ms,
    )


def make_cues(words: Sequence[Word], settings: Settings, span: Span) -> list[Cue]:
    """The cues the segmenter makes of `words`, as the segment step makes them, kept inside the
    part so that they never reach a cue outside it."""
    if conversion := settings.conversion:
        texts = conversion.convert([w.text for w in words])
        words = [replace(w, text=t) for w, t in zip(words, texts, strict=True)]
    text = " ".join(w.text for w in words)
    segment = Segment(text, words[0].start_ms, words[-1].end_ms, tuple(words))
    if settings.source.mixed:
        rules = {member.code: settings.rules_of(member.code) for member in settings.source.members}
        made = to_mixed_cues([segment], rules)
    else:
        made = to_cues([segment], settings.cue_rules, settings.source_lang)
    return [
        replace(
            cue,
            start_ms=max(cue.start_ms, span.start_ms),
            end_ms=max(min(cue.end_ms, span.end_ms), max(cue.start_ms, span.start_ms)),
        )
        for cue in made
    ]


@dataclass(frozen=True, slots=True)
class Splice:
    """The cues as said after the part's cues were replaced. `cues` are numbered from 1 in time
    order. `ids` gives the new id of each cue that stays, by its old id, and `made` are the ids
    of the cues made from the new words."""

    cues: tuple[Cue, ...]
    ids: Mapping[int, int]
    made: frozenset[int]

    def carry(self, translated: Sequence[Cue]) -> list[Cue]:
        """A translation's cues to go with `cues`: each one that stays keeps its text and times
        under its new id, and each new one is the cue as said, with no translation yet."""
        old_of = {new: old for old, new in self.ids.items()}
        had = {cue.id: cue for cue in translated}
        carried: list[Cue] = []
        for cue in self.cues:
            was = had.get(old_of.get(cue.id, -1))
            carried.append(cue if was is None else replace(was, id=cue.id))
        return carried


def splice(cues: Sequence[Cue], span: Span, made: Sequence[Cue]) -> Splice:
    """`cues` with those the part overlaps replaced by `made`, numbered again."""
    outside = [cue for cue in cues if not span.overlaps(cue)]
    before = [cue for cue in outside if cue.end_ms <= span.start_ms]
    after = [cue for cue in outside if cue.end_ms > span.start_ms]
    new = len(before) + 1
    made_ids = frozenset(range(new, new + len(made)))
    numbered = [
        *(replace(cue, id=n) for n, cue in enumerate(before, start=1)),
        *(replace(cue, id=n, zh="") for n, cue in enumerate(made, start=new)),
        *(replace(cue, id=n) for n, cue in enumerate(after, start=new + len(made))),
    ]
    stay = [*before, *after]
    kept = [cue for cue in numbered if cue.id not in made_ids]
    ids = {old.id: now.id for old, now in zip(stay, kept, strict=True)}
    return Splice(tuple(numbered), ids, made_ids)


def splice_words(words: Sequence[Word], span: Span, new: Sequence[Word]) -> list[Word]:
    """The recognised words with those of the part replaced by `new`."""
    outside = [w for w in words if not span.start_ms <= (w.start_ms + w.end_ms) // 2 < span.end_ms]
    return sorted([*outside, *new], key=lambda w: w.start_ms)


class NotReady(Exception):
    """The project has no subtitles to recognise a part of again."""


class BadRange(ValueError):
    """The part asked for is not one of the video."""


def _source_cues(project: Project, folder: Path) -> list[Cue]:
    source = get_source(project.source_lang)
    path = folder / source.files.subs
    if project.steps[Step.SEGMENT].status is not StepStatus.DONE or not path.is_file():
        raise noticed(NotReady, notices.CUES_NO_SUBTITLES())
    return parse_subs(read_text_file(path))


def _clock(ms: int, exact: bool) -> str:
    seconds, milli = divmod(max(0, ms), 1000)
    hours, rest = divmod(seconds, 3600)
    said = f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"
    return f"{said}.{milli:03d}" if exact else said


def _times(start_ms: int, end_ms: int) -> dict[str, str]:
    """The start and end as a person reads them, to the millisecond when either is not on a whole
    second, so that two times in one second never read the same."""
    exact = start_ms % 1000 != 0 or end_ms % 1000 != 0
    return {"start": _clock(start_ms, exact), "end": _clock(end_ms, exact)}


def check_range(start_ms: int, end_ms: int, length_ms: int | None) -> tuple[int, int]:
    """The part asked for, with its end kept inside the video when its length is known."""
    if length_ms:
        end_ms = min(end_ms, length_ms)
    if start_ms < 0 or end_ms <= start_ms:
        raise noticed(BadRange, notices.REDO_RANGE_BAD(**_times(start_ms, end_ms)))
    return start_ms, end_ms


def part_of(cues: Sequence[Cue], start_ms: int, end_ms: int) -> Span:
    """The part `expand` makes of `start_ms` to `end_ms`. Raises `BadRange` when it is shorter
    than `SHORTEST_MS`, too short to hold a word the engine can tell."""
    span = expand(cues, start_ms, end_ms)
    if span.end_ms - span.start_ms < SHORTEST_MS:
        raise noticed(BadRange, notices.REDO_RANGE_SHORT(**_times(start_ms, end_ms)))
    return span


def target_langs(project: Project, folder: Path) -> list[Language]:
    """Every language the project holds a cue file of: finished or stopped halfway."""
    return [
        get_language(code)
        for code in project.languages()
        if (folder / get_language(code).files.subs).is_file()
        or (folder / translate_draft(get_language(code))).is_file()
    ]


def summary_exists(project: Project, folder: Path) -> bool:
    names = [get_language(code).files.summary for code in project.languages()]
    return any((folder / name).is_file() for name in (*names, ENGLISH_SUMMARY_FILE))


@dataclass(frozen=True, slots=True)
class Plan:
    span: Span
    cues_replaced: int
    edits_replaced: int
    languages: tuple[str, ...]
    summary_exists: bool
    undo: redo_files.Undo | None


def plan(project: Project, folder: Path, start_ms: int, end_ms: int, length_ms: int | None) -> Plan:
    """What recognising the part from `start_ms` to `end_ms` again would replace. Raises
    `BadRange` for a part that is not one of the video and `NotReady` without subtitles."""
    start_ms, end_ms = check_range(start_ms, end_ms, length_ms)
    project_folders.settle_redo(folder)
    cues = _source_cues(project, folder)
    span = part_of(cues, start_ms, end_ms)
    replaced = {cue.id for cue in cues if span.overlaps(cue)}
    edits = sum(
        1
        for lang in target_langs(project, folder)
        for cue in cue_edits.edited(folder, lang)
        if cue.id in replaced
    )
    with project_folders.LOCK:
        undo = redo_files.last(folder)
    return Plan(
        span,
        len(replaced),
        edits,
        tuple(finished_languages(project, folder)),
        summary_exists(project, folder),
        undo,
    )


def recorded_engine(folder: Path) -> str | None:
    """The engine that recognised the project's words, as `segments.json` says."""
    try:
        doc: object = json.loads(read_text_file(folder / File.WORDS))
    except (OSError, ValueError, FormatError):
        return None
    engine = cast("dict[str, object]", doc).get("engine") if isinstance(doc, dict) else None
    return engine if isinstance(engine, str) and engine else None


@dataclass(frozen=True, slots=True)
class Result:
    span: Span
    cues_before: int
    """The cues the part had."""
    cues_after: int
    """The cues the part has now."""
    summary_stale: bool
    failed: Mapping[str, tuple[int, ...]]
    """By language, the new cues whose translation failed every attempt."""


Report = Callable[[Progress, float], None]


def _cancellable(chat: ChatFn, cancel: threading.Event) -> ChatFn:
    def ask(messages: Sequence[Message], temperature: float) -> str:
        if cancel.is_set():
            raise Cancelled("cancelled before the next request to the model")
        return chat(messages, temperature)

    return ask


@dataclass(frozen=True, slots=True)
class _Translated:
    cues: list[Cue]
    failed: tuple[translating.Failure, ...]
    terms: term_fix.FixReport | None


def _translate(
    cues: list[Cue],
    made: frozenset[int],
    llm: LlmSession,
    settings: Settings,
    cancel: threading.Event,
    progress: Callable[[float], None],
) -> _Translated:
    """`cues` with the cues `made` translated, the others as they are, and the fixes of the term
    lists that are on in the new ones."""
    chat = _cancellable(llm.translate, cancel)
    pick = llm.translate_for

    def chat_for(size: int) -> ChatFn:
        return _cancellable(pick(size), cancel) if pick else chat

    # Only the new cues may be empty, or the run would translate an old one that failed again.
    # The model never sees a neighbour's translation, only its source, so any text holds the place.
    held = [c if c.id in made or c.zh else replace(c, zh=c.src) for c in cues]
    failures: list[translating.Failure] = []
    others = len(cues) - len(made)

    def step(p: translating.Progress) -> None:
        progress((p.done - others) / max(len(made), 1))

    done = translating.run(
        held,
        chat,
        settings.glossary,
        batch_size=settings.batch_size,
        on_progress=step,
        keep_english=True,
        lang=settings.lang,
        source=settings.source,
        on_failure=failures.append,
        chat_for=chat_for if pick else None,
    )
    out = [new if new.id in made else old for old, new in zip(cues, done, strict=True)]
    entries = [e for e in settings.glossary if e.listed]
    if not entries:
        return _Translated(out, tuple(failures), None)
    report = term_fix.correct(
        out,
        entries,
        llm.translate_for(term_fix.BATCH_LINES) if llm.translate_for else llm.translate,
        settings.lang,
        settings.source.toward(settings.lang),
        auto=True,
        only=made,
    )
    return _Translated(out, tuple(failures), report if report.fixes else None)


def _renumbered_report(
    report: term_fix.FixReport | None, ids: Mapping[int, int]
) -> term_fix.FixReport | None:
    if report is None:
        return None
    fixes = tuple(replace(f, cue_id=ids[f.cue_id]) for f in report.fixes if f.cue_id in ids)
    return replace(report, fixes=fixes)


def _lang_files(lang: Language) -> tuple[str, ...]:
    return (
        lang.files.subs,
        lang.files.srt,
        lang.files.ass,
        lang.files.vtt,
        translate_draft(lang),
        cue_edits.edits_file(lang),
        cue_failures.failures_file(lang),
        term_fix.fixes_file(lang),
    )


def _write_lang(
    staging: Path,
    lang: Language,
    source: SourceLanguage,
    cut: Splice,
    translated: _Translated | None,
) -> None:
    """Carry one language's files over to the new ids in `staging`, with its new cues as
    `translated` made them, or empty in a translation that has not finished."""
    for name in (lang.files.subs, translate_draft(lang)):
        if (staging / name).is_file():
            carried = cut.carry(parse_subs(read_text_file(staging / name)))
            write_text_file(staging / name, render_subs(carried))
    cue_edits.renumber(staging, lang, cut.ids)
    had = cue_failures.read(staging, lang)
    failed = [cut.ids[i] for i in had.failed if i in cut.ids]
    english = [cut.ids[i] for i in had.english if i in cut.ids]
    report = _renumbered_report(term_fix.read_report(staging, lang), cut.ids)
    if translated is not None:
        failed += [f.cue_id for f in translated.failed]
        english += [f.cue_id for f in translated.failed if f.english]
        cues = translated.cues
        if translated.terms is not None:
            fixed = term_fix.apply(cues, translated.terms)
            cue_edits.record(staging, lang, cues, fixed)
            cues = fixed
            report = term_fix.merged(report, translated.terms, cut.made)
        write_text_file(staging / lang.files.subs, render_subs(cues))
        write_exports(staging, cues, lang, source)
    cue_failures.write(staging, lang, failed, english)
    if report is None or not report.fixes:
        term_fix.drop_report(staging, lang)
    else:
        term_fix.write_report(staging, lang, report)


def _every_translation() -> set[str]:
    """The cue files of every language, so that a translation made after the part ends its undo,
    which would leave it numbered as the cues it replaced no longer are."""
    langs = LANGUAGES.values()
    return {name for lang in langs for name in (lang.files.subs, translate_draft(lang))}


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def run(
    video: Path,
    live: Path,
    start_ms: int,
    end_ms: int,
    speech: tuple[Settings, Ports],
    targets: Sequence[tuple[Settings, Ports]],
    *,
    cancel: threading.Event,
    progress: Report,
) -> Result:
    """Recognise the part from `start_ms` to `end_ms` of `video` again with `speech`, translate its
    new cues into each of `targets`, the finished languages, each with the model its own ports
    open, and swap the changed files into the
    project at `live` at once. The project is not changed when this raises.

    Raises `PipelineError` from `NoSpeechError` when the part has no words, and `Cancelled` once
    `cancel` is set before the swap."""
    settings, ports = speech
    project_folders.claim(live)
    project = parse_project(read_text_file(live / PROJECT_JSON))
    cues = _source_cues(project, live)
    try:
        span = part_of(cues, start_ms, end_ms)
    except BadRange as exc:
        raise PipelineError(Step.ASR, str(exc)) from exc
    source = get_source(project.source_lang)

    def asr(fraction: float) -> None:
        if cancel.is_set():
            raise Cancelled("recognition was cancelled")
        progress(Progress(Step.ASR, fraction), _ASR_SHARE * fraction)

    progress(Progress(Step.AUDIO, 0.0), 0.0)
    audio = live / File.AUDIO
    try:
        ports.extract_audio(video, audio, cancel)
        chunks = chunks_for(span, wav_duration_ms(audio))
        if not chunks:
            raise noticed(BadRange, notices.REDO_RANGE_SHORT(**_times(start_ms, end_ms)))
        if settings.source.mixed:
            window = Chunk(chunks[0].start_ms, chunks[-1].end_ms)
            chunks = mixed_chunks(window, _pause_pieces(ports.split_vad, audio, window))
        asr(0.0)
        heard = ports.transcribe(audio, chunks, asr, cancel)
    except Exception as exc:
        if cancel.is_set() or isinstance(exc, Cancelled):
            raise Cancelled("recognition was cancelled") from exc
        raise PipelineError(Step.ASR, str(exc) or type(exc).__name__) from exc
    if cancel.is_set():
        raise Cancelled("recognition was cancelled")
    words = words_in(heard, span)
    if not words:
        said = notices.REDO_NO_SPEECH()
        raise PipelineError(Step.ASR, said.message) from noticed(NoSpeechError, said)
    cut = splice(cues, span, make_cues(words, settings, span))

    langs = target_langs(project, live)
    translated: dict[str, _Translated] = {}
    share = (1 - _ASR_SHARE - _WRITE_SHARE) / max(len(targets), 1)
    for index, (target, own) in enumerate(targets):
        lang = target.lang
        carried = cut.carry(parse_subs(read_text_file(live / lang.files.subs)))

        def told(fraction: float, index: int = index) -> None:
            at = _ASR_SHARE + share * (index + min(max(fraction, 0.0), 1.0))
            progress(Progress(Step.TRANSLATE, fraction), at)

        try:
            with own.open_llm(cancel) as llm:
                translated[lang.code] = _translate(carried, cut.made, llm, target, cancel, told)
        except Exception as exc:
            if cancel.is_set() or isinstance(exc, Cancelled):
                raise Cancelled("translation was cancelled") from exc
            raise PipelineError(Step.TRANSLATE, str(exc) or type(exc).__name__) from exc
    if cancel.is_set():
        raise Cancelled("cancelled before the new subtitles were put in place")

    progress(Progress(Step.EXPORT, 0.0), 1 - _WRITE_SHARE)
    names = {source.files.subs, source.files.srt, File.WORDS.value}
    names.update(name for lang in langs for name in _lang_files(lang))
    with project_folders.LOCK:
        staging = redo_files.stage(live, names)
        try:
            write_text_file(staging / source.files.subs, render_subs(cut.cues))
            if (staging / source.files.srt).is_file():
                write_text_file(staging / source.files.srt, render_srt(cut.cues, "en"))
            if (staging / File.WORDS).is_file():
                said = read_text_file(staging / File.WORDS)
                engine = recorded_engine(staging) or settings.asr_engine
                spoken = splice_words(parse_words(said), span, words)
                write_text_file(staging / File.WORDS, render_words(engine, spoken))
            for lang in langs:
                _write_lang(staging, lang, source, cut, translated.get(lang.code))
            undo = redo_files.Undo(span.start_ms, span.end_ms, _now_ms())
            redo_files.commit(live, names, undo, _every_translation())
        except BaseException:
            with suppress(OSError):
                redo_files.settle(live)
            raise
    failed = {
        code: tuple(sorted(f.cue_id for f in done.failed)) for code, done in translated.items()
    }
    return Result(
        span,
        len(cues) - len(cut.ids),
        len(cut.made),
        summary_exists(project, live),
        {code: ids for code, ids in failed.items() if ids},
    )


def undo(live: Path) -> redo_files.Undo | None:
    """Put back the files the last recognised part replaced. None when there is nothing to put
    back."""
    with project_folders.LOCK:
        return redo_files.undo(live)
