"""The cached, resumable pipeline from a video to subtitles and a summary.

One table (`STEPS`) says, for each step, which steps it reads, which files it writes and what its
cache key is made of. `run` walks the table. A step is skipped when `project.json` says it is done
under the same key and its files exist. Keys chain, so a change reaches exactly the steps that
read from it. The speech steps of a translated project are the exception: they are not run again,
whatever their keys say. Everything that starts a process or touches the network is behind `Ports`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, ExitStack
from dataclasses import asdict, astuple, dataclass, field, replace
from enum import StrEnum
from functools import cache
from importlib.resources import files as package_files
from pathlib import Path
from typing import NoReturn

from backend.core import (
    cue_edits,
    cue_failures,
    notices,
    recognition,
    summarize,
    term_fix,
    translate,
)
from backend.core.artifacts import parse_chunks, parse_words, render_chunks, render_words
from backend.core.audio import partial_name
from backend.core.damaged import was_set_aside
from backend.core.ja_terms import SOURCE_FIXES
from backend.core.languages import ENGLISH, LANGUAGES, Language
from backend.core.languages import get as get_language
from backend.core.line_breaks import SCREEN_RULES, to_screens
from backend.core.model import (
    DEFAULT_SOURCE,
    SPEECH_STEPS,
    Cue,
    FormatError,
    Project,
    Segment,
    Step,
    StepState,
    StepStatus,
    Word,
)
from backend.core.notices import Notice, noticed
from backend.core.segmenter import CueRules, to_cues, to_mixed_cues
from backend.core.source_langs import SourceLanguage, get_source
from backend.core.subtitle_io import (
    parse_project,
    parse_subs,
    read_text_file,
    render_ass,
    render_project,
    render_srt,
    render_subs,
    render_vtt,
    write_text_file,
)
from backend.core.translate import BATCH_SIZE, DEFAULT_GLOSSARY, GlossaryEntry
from backend.core.vad import Chunk, VadParams
from backend.core.zh_script import Conversion
from backend.llm.ask import ChatFn
from backend.llm.client import Message

log = logging.getLogger(__name__)

PROJECT_JSON = "project.json"
LLM_LOG = "llama-server.log"
"""Where a run on the local model writes the server's log."""
MIXED_CUT = "pauses-300-guard-tail-1"
UNSPACED_CUT = "numbers-whole-1"
"""How cues of an unspaced language (Japanese) are cut. A talk with no finished translation that
was cut by an older rule is cut again."""
JAPANESE_UNITS = "finals-3"
"""How the cues of a Japanese talk are grouped into sentences for translation."""


class File(StrEnum):
    """The file names in a project folder that depend on neither language. The others are
    `Language.files` and `SourceLanguage.files`."""

    AUDIO = "audio.wav"
    CHUNKS = "chunks.json"
    WORDS = "segments.json"
    SUMMARY_EN = summarize.ENGLISH_SUMMARY_FILE
    AUDIO_STAMP = "audio.wav.src.json"


class PipelineError(Exception):
    """A step failed. `step` is the one that raised, and `__cause__` is its error."""

    def __init__(self, step: Step, message: str) -> None:
        super().__init__(f"{step.value}: {message}")
        self.step = step

    @staticmethod
    def raised_by(step: Step, text: str | None) -> bool:
        """Whether `text` says that `step` failed, for a caller that kept only the text."""
        return text is not None and text.startswith(f"{step.value}: ")


class Cancelled(Exception):
    """The cancel event was set. The running step is recorded as failed and a rerun resumes it."""


class NoSpeechError(Exception):
    """The ASR engine returned no words."""


def keeps_script(source_lang: str, keep_script: bool) -> bool:
    """Whether keeping the recognised characters means anything for this source. Only a source
    that otherwise rewrites them has the choice."""
    return keep_script and get_source(source_lang).script is not None


@dataclass(frozen=True, slots=True)
class Settings:
    """Everything that decides what the outputs are. Identities are strings that change when the
    model or runtime does. Nothing here is a path, so every field can be part of a cache key."""

    asr_engine: str
    asr_identity: str
    vad_identity: str
    llm_identity: str
    source_lang: str = DEFAULT_SOURCE
    vad: VadParams = field(default_factory=VadParams)
    cues: CueRules | None = None
    """The cue rules. None takes the source language's own."""
    glossary: tuple[GlossaryEntry, ...] = DEFAULT_GLOSSARY
    target_lang: str = ""
    """Empty takes the source's own default, so after construction it is always a code."""
    summary_en: bool = False
    batch_size: int = BATCH_SIZE
    keep_script: bool = False
    """Leave the recognised characters as the engine wrote them, for a source that otherwise
    rewrites them (`SourceLanguage.script`)."""

    def __post_init__(self) -> None:
        source = get_source(self.source_lang)
        object.__setattr__(self, "keep_script", keeps_script(self.source_lang, self.keep_script))
        if not self.target_lang:
            object.__setattr__(self, "target_lang", source.home)
        if not source.supports(self.lang):
            raise ValueError(
                f"{source.name} speech can be translated into {source.allowed_targets()}, "
                f"not {self.target_lang}"
            )

    @property
    def lang(self) -> Language:
        return get_language(self.target_lang)

    @property
    def source(self) -> SourceLanguage:
        return get_source(self.source_lang)

    @property
    def cue_rules(self) -> CueRules:
        return self.cues or self.source.cues

    @property
    def conversion(self) -> Conversion | None:
        """How this job rewrites the recognised characters, if it does."""
        return None if self.keep_script else self.source.script

    def rules_of(self, lang: str) -> CueRules:
        """The cue rules for cues spoken in `lang`."""
        return self.cues or self.source.of(lang).cues

    @property
    def summary_langs(self) -> tuple[str, ...]:
        """The summaries to write: one in the target language, and one in English when asked and
        the target is not English already."""
        both = self.summary_en and self.target_lang != ENGLISH
        return (self.target_lang, ENGLISH) if both else (self.target_lang,)


@dataclass(frozen=True, slots=True)
class LlmSession:
    """The chat functions of one open LLM. Summary replies are capped. So are translations on the
    app's own server, by `translate_for`; `translate` has only a limit its source asks for."""

    translate: ChatFn
    summarize: ChatFn
    translate_for: Callable[[int], ChatFn] | None = None
    """The chat for a translation request about that many cues, or None to use `translate`."""
    reseed: Callable[[int], LlmSession] | None = None
    """The same chats sampling with another seed, so a line asked for again can get another
    reply. None where the chats cannot take one."""


ProgressCb = Callable[[float], None]


@dataclass(frozen=True, slots=True)
class Ports:
    """What touches a process, the GPU or the network. Tests replace these."""

    extract_audio: Callable[[Path, Path, threading.Event], None]
    split_vad: Callable[[Path], list[Chunk]]
    transcribe: Callable[[Path, Sequence[Chunk], ProgressCb, threading.Event], list[Word]]
    open_llm: Callable[[threading.Event], AbstractContextManager[LlmSession]]
    warnings: tuple[Notice, ...] = ()
    """What the person should hear about how these ports were chosen, while the run goes on."""


@dataclass(frozen=True, slots=True)
class Progress:
    step: Step
    fraction: float
    message: str = ""


@dataclass(frozen=True, slots=True)
class StepReport:
    step: Step
    ran: bool
    seconds: float


@dataclass(frozen=True, slots=True)
class RunReport:
    steps: tuple[StepReport, ...]
    total_s: float
    edits_kept: int = 0
    edits_unmatched: int = 0
    summary_degraded: bool = False
    failed_cues: tuple[int, ...] = ()
    """Cues of this run's translation that failed every attempt and have no translation, or keep
    their source text, as the route of the source says. A cached translation reports none."""
    english_cues: tuple[int, ...] = ()
    """Cues that failed every attempt in the target language and show their English instead."""

    @property
    def ran(self) -> tuple[Step, ...]:
        return tuple(r.step for r in self.steps if r.ran)

    @property
    def overhead_s(self) -> float:
        """Total time minus the time inside step bodies."""
        return self.total_s - sum(r.seconds for r in self.steps)

    def describe(self) -> str:
        rows = [
            f"{r.step.value:<10} {'ran' if r.ran else 'cached':<7} {r.seconds:8.1f} s"
            for r in self.steps
        ]
        rows.append(f"{'overhead':<10} {'':<7} {self.overhead_s:8.1f} s")
        rows.append(f"{'total':<10} {'':<7} {self.total_s:8.1f} s")
        if self.edits_kept or self.edits_unmatched:
            rows.append(
                f"kept {self.edits_kept} edited cues, {self.edits_unmatched} edits did not fit"
            )
        if self.summary_degraded:
            rows.append("summary degraded: it failed the language check and was kept anyway")
        if self.failed_cues or self.english_cues:
            rows.append(
                f"{len(self.failed_cues)} cues failed every attempt, "
                f"{len(self.english_cues)} of them show their English"
            )
        return "\n".join(rows)


@dataclass(frozen=True, slots=True)
class _Ctx:
    """What a step body gets."""

    step: Step
    dir: Path
    video: Path
    settings: Settings
    ports: Ports
    cancel: threading.Event
    report: Callable[[Step, float, str], None]
    llm: Callable[[], LlmSession]
    notes: dict[str, int]
    failures: list[translate.Failure]

    def path(self, name: str) -> Path:
        return self.dir / name

    def progress(self, fraction: float, message: str = "") -> None:
        if self.cancel.is_set():
            raise Cancelled(f"{self.step.value} was cancelled")
        self.report(self.step, min(max(fraction, 0.0), 0.99), message)


@dataclass(frozen=True, slots=True)
class _StepSpec:
    step: Step
    version: int
    needs: tuple[Step, ...]
    outputs: Callable[[Settings], tuple[str, ...]]
    key_parts: Callable[[Settings, str], object]
    body: Callable[[_Ctx], None]
    partials: Callable[[Settings], tuple[str, ...]] = lambda s: ()


def _read(ctx: _Ctx, name: str) -> str:
    return read_text_file(ctx.path(name))


def _audio(ctx: _Ctx) -> None:
    ctx.ports.extract_audio(ctx.video, ctx.path(File.AUDIO), ctx.cancel)


def _vad(ctx: _Ctx) -> None:
    chunks = ctx.ports.split_vad(ctx.path(File.AUDIO))
    write_text_file(ctx.path(File.CHUNKS), render_chunks(chunks))


def _asr(ctx: _Ctx) -> None:
    chunks = parse_chunks(_read(ctx, File.CHUNKS))
    words = ctx.ports.transcribe(ctx.path(File.AUDIO), chunks, ctx.progress, ctx.cancel)
    if not words:
        raise noticed(NoSpeechError, notices.NO_SPEECH())
    write_text_file(ctx.path(File.WORDS), render_words(ctx.settings.asr_engine, words))


def _segment(ctx: _Ctx) -> None:
    words = parse_words(_read(ctx, File.WORDS))
    if conversion := ctx.settings.conversion:
        texts = conversion.convert([w.text for w in words])
        words = [replace(w, text=t) for w, t in zip(words, texts, strict=True)]
    text = " ".join(w.text for w in words)
    segment = Segment(text, words[0].start_ms, words[-1].end_ms, tuple(words))
    settings = ctx.settings
    if settings.source.mixed:
        rules = {member.code: settings.rules_of(member.code) for member in settings.source.members}
        cues = to_mixed_cues([segment], rules)
    else:
        cues = to_cues([segment], settings.cue_rules, settings.source_lang)
    write_text_file(ctx.path(ctx.settings.source.files.subs), render_subs(cues))


def translate_draft(lang: Language) -> str:
    """Where a translation that is to replace an older one is built, so the older one stays
    until the new one is whole."""
    return f"{Path(lang.files.subs).stem}.draft.json"


def _translate(ctx: _Ctx) -> None:
    final = ctx.path(ctx.settings.lang.files.subs)
    draft = ctx.path(translate_draft(ctx.settings.lang))
    building = draft if draft.is_file() else final
    translate.translate_file(
        ctx.path(ctx.settings.source.files.subs),
        building,
        ctx.llm().translate,
        ctx.settings.glossary,
        batch_size=ctx.settings.batch_size,
        on_progress=lambda p: ctx.progress(p.done / max(p.total, 1)),
        keep_english=True,
        lang=ctx.settings.lang,
        source_lang=ctx.settings.source,
        on_failure=ctx.failures.append,
        chat_for=ctx.llm().translate_for,
    )
    if building == draft:
        write_text_file(final, read_text_file(draft))
        draft.unlink()
    cue_failures.write(
        ctx.dir,
        ctx.settings.lang,
        [f.cue_id for f in ctx.failures],
        [f.cue_id for f in ctx.failures if f.english],
    )
    kept = cue_edits.reapply(ctx.dir, ctx.settings.lang)
    ctx.notes["edits_kept"] = kept.kept
    ctx.notes["edits_unmatched"] = kept.unmatched
    _fix_terms(ctx)


def _fix_terms(ctx: _Ctx) -> None:
    """With term lists on, correct the listed terms the translation got wrong (`term_fix`), as
    the person's corrections, and keep the report of them and of the suggestions for the review.
    A line the person corrected is theirs and stays as it is."""
    entries = [e for e in ctx.settings.glossary if e.listed]
    lang = ctx.settings.lang
    term_fix.drop_report(ctx.dir, lang)
    if not entries:
        return
    path = ctx.path(lang.files.subs)
    cues = parse_subs(read_text_file(path))
    llm = ctx.llm()
    report = term_fix.correct(
        cues,
        entries,
        llm.translate_for(term_fix.BATCH_LINES) if llm.translate_for else llm.translate,
        lang,
        ctx.settings.source.toward(lang),
        auto=True,
        skip={c.id for c in cue_edits.applied(ctx.dir, lang)},
        on_progress=lambda done, total: ctx.progress(0.99),
    )
    if term_fix.changes(report):
        fixed = term_fix.apply(cues, report)
        cue_edits.record(ctx.dir, lang, cues, fixed)
        write_text_file(path, render_subs(fixed))
    if report.fixes:
        term_fix.write_report(ctx.dir, lang, report)


def write_exports(
    folder: Path, cues: Sequence[Cue], lang: Language, source: SourceLanguage
) -> None:
    files = lang.files
    screen = source.toward(lang).screen
    shown = to_screens(cues, lang.wrap, screen)
    write_text_file(folder / source.files.srt, render_srt(cues, "en"))
    write_text_file(folder / files.srt, render_srt(shown, "zh"))
    write_text_file(folder / files.ass, render_ass(shown, lang.wrap, screen))
    write_text_file(folder / files.vtt, render_vtt(shown, "bilingual"))


def _export(ctx: _Ctx) -> None:
    lang = ctx.settings.lang
    write_exports(ctx.dir, parse_subs(_read(ctx, lang.files.subs)), lang, ctx.settings.source)


def _summarize(ctx: _Ctx) -> None:
    summarize.summarize_file(
        ctx.path(ctx.settings.source.files.subs),
        ctx.path(ctx.settings.lang.files.summary),
        ctx.llm().summarize,
        ctx.settings.summary_langs,
        ctx.settings.glossary,
        source_lang=ctx.settings.source.toward(ctx.settings.lang),
        on_progress=lambda p: ctx.progress(p.done / max(p.total, 1), p.stage),
        on_degraded=lambda lang: ctx.notes.update(summary_degraded=1),
    )


@cache
def _prompt_digest(*names: str) -> str:
    digest = hashlib.blake2b(digest_size=8)
    for name in names:
        digest.update((package_files("backend.core") / "prompts" / name).read_bytes())
    return digest.hexdigest()


@cache
def _translate_prompt_digest(code: str, source: str) -> str:
    """The digest of the translation prompt for talks in `source` as `code` sees it, glossary left
    unfilled."""
    language = get_language(code)
    chosen = get_source(source).toward(language)
    text = "".join(
        translate.system_prompt_template(language, member)
        + (repr(member.terms) if member.terms else "")
        + (repr(SOURCE_FIXES) if member.fix_from_source else "")
        for member in chosen.members or (chosen,)
    )
    return hashlib.blake2b(text.encode("utf-8"), digest_size=8).hexdigest()


def _summary_prompt_digest(settings: Settings) -> str:
    """The digest of the summary notes prompt of the source as it is translated into the target.
    The marks of a target's own notes prompt are part of it."""
    routed = settings.source.toward(settings.lang)
    digest = _prompt_digest(routed.summary_map, "summarize_reduce.md")
    if not routed.summary_marks:
        return digest
    marks = "|".join(f"{mark}={text}" for mark, text in sorted(routed.summary_marks.items()))
    return hashlib.blake2b(f"{digest}|{marks}".encode(), digest_size=8).hexdigest()


def _screen_key(settings: Settings) -> dict[str, object]:
    """How the translation is cut into screens, for the files made from it. A route that does not
    cut adds nothing, so its key is what it was."""
    screen = settings.source.toward(settings.lang).screen
    return {} if screen is None else {"screen": [SCREEN_RULES, asdict(screen)]}


def _lang_key(settings: Settings) -> dict[str, str]:
    """The target language, for the cache keys that depend on it. The default language adds
    nothing, so a project made before languages existed stays cached."""
    return {} if settings.lang.is_default else {"lang": settings.target_lang}


def _source_key(settings: Settings) -> dict[str, str]:
    """The source language, for the cache keys that depend on it. English adds nothing, so a
    project made before there were other languages stays cached."""
    return {} if settings.source_lang == DEFAULT_SOURCE else {"source": settings.source_lang}


def _rules_key(rules: CueRules) -> dict[str, object]:
    """The cue rules for a cache key. The two fields that only unspaced text uses are left out
    while they are at their defaults, so the key of an English project is what it was."""
    key = asdict(rules)
    if rules.break_words is None:
        del key["break_words"]
    if not rules.unspaced:
        del key["unspaced"]
    else:
        key["cut"] = UNSPACED_CUT
    if rules.max_cps == CueRules().max_cps:
        del key["max_cps"]
    return key


def _units_key(settings: Settings) -> dict[str, str]:
    """How sentences are grouped for translation. English adds nothing, so its key is unchanged."""
    return {} if settings.source_lang == DEFAULT_SOURCE else {"units": JAPANESE_UNITS}


def _cut_key(settings: Settings) -> dict[str, str]:
    """A talk in two languages is cut at its pauses and recognised in passes (`engines.mixed`).
    The label changes when those rules do, so the chunks and the words of a talk with no finished
    translation are made again."""
    return {"cut": MIXED_CUT} if settings.source.mixed else {}


def _segment_rules_key(settings: Settings) -> object:
    if not settings.source.mixed:
        return _rules_key(settings.cue_rules)
    return {m.code: _rules_key(settings.rules_of(m.code)) for m in settings.source.members}


def _script_key(settings: Settings) -> dict[str, str]:
    """The rewriting of the recognised characters. A job that does none adds nothing."""
    return {"script": settings.conversion.key} if settings.conversion else {}


def _glossary(settings: Settings) -> list[dict[str, object]]:
    return [entry.key() for entry in settings.glossary]


def _summary_files(settings: Settings) -> tuple[str, ...]:
    return tuple(
        File.SUMMARY_EN.value if lang == ENGLISH else settings.lang.files.summary
        for lang in settings.summary_langs
    )


def _drop_old_english_summary(project: Project, folder: Path, settings: Settings) -> None:
    """After a summary that includes no English one, remove the English summary an earlier run
    left, unless another language's finished summary may be what wrote it."""
    if ENGLISH in settings.summary_langs:
        return
    others = (states[Step.SUMMARIZE] for states in project.parked.values())
    if not any(state.status is StepStatus.DONE for state in others):
        (folder / File.SUMMARY_EN).unlink(missing_ok=True)


STEPS: tuple[_StepSpec, ...] = (
    _StepSpec(
        Step.AUDIO,
        1,
        (),
        lambda s: (File.AUDIO.value,),
        lambda s, video: {"video": video},
        _audio,
        partials=lambda s: (File.AUDIO_STAMP.value,),
    ),
    _StepSpec(
        Step.VAD,
        1,
        (Step.AUDIO,),
        lambda s: (File.CHUNKS.value,),
        lambda s, video: {"vad": s.vad_identity, "params": asdict(s.vad), **_cut_key(s)},
        _vad,
    ),
    _StepSpec(
        Step.ASR,
        1,
        (Step.VAD,),
        lambda s: (File.WORDS.value,),
        lambda s, video: {
            "engine": s.asr_engine,
            "model": s.asr_identity,
            "lang": s.source_lang,
            **_cut_key(s),
        },
        _asr,
    ),
    _StepSpec(
        Step.SEGMENT,
        1,
        (Step.ASR,),
        lambda s: (s.source.files.subs,),
        lambda s, video: {"rules": _segment_rules_key(s), **_script_key(s)},
        _segment,
    ),
    _StepSpec(
        Step.TRANSLATE,
        2,
        (Step.SEGMENT,),
        lambda s: (s.lang.files.subs,),
        lambda s, video: {
            "llm": s.llm_identity,
            "glossary": _glossary(s),
            "batch": s.batch_size,
            "prompt": _translate_prompt_digest(s.target_lang, s.source_lang),
            **_units_key(s),
            **_source_key(s),
            **_lang_key(s),
        },
        _translate,
        partials=lambda s: (translate_draft(s.lang),),
    ),
    _StepSpec(
        Step.EXPORT,
        1,
        (Step.TRANSLATE,),
        lambda s: (s.source.files.srt, s.lang.files.srt, s.lang.files.ass, s.lang.files.vtt),
        lambda s, video: {**_lang_key(s), **_screen_key(s)},
        _export,
    ),
    _StepSpec(
        Step.SUMMARIZE,
        1,
        (Step.SEGMENT,),
        _summary_files,
        lambda s, video: {
            "llm": s.llm_identity,
            "langs": list(s.summary_langs),
            "glossary": _glossary(s),
            "prompt": _summary_prompt_digest(s),
            **_source_key(s),
            "map_text": hashlib.blake2b(
                "|".join(summarize.MAP_FRAMING).encode("utf-8"), digest_size=8
            ).hexdigest(),
        },
        _summarize,
        partials=lambda s: (s.lang.files.summary_parts,),
    ),
)


def _check_table() -> None:
    assert [spec.step for spec in STEPS] == list(Step), "STEPS must list every Step in order"
    seen: set[Step] = set()
    for spec in STEPS:
        assert set(spec.needs) <= seen, f"{spec.step} needs a step that comes later"
        seen.add(spec.step)


_check_table()


def derive_key(spec: _StepSpec, settings: Settings, video: str, upstream: dict[Step, str]) -> str:
    """The step's cache key: its version, its own settings, and the keys of the steps it reads."""
    material = [
        spec.step.value,
        spec.version,
        spec.key_parts(settings, video),
        [upstream[need] for need in spec.needs],
    ]
    text = json.dumps(material, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.blake2b(text.encode("ascii"), digest_size=16).hexdigest()


def _video_fingerprint(video: Path) -> str:
    stat = video.stat()
    return f"{stat.st_size}:{stat.st_mtime_ns}"


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


class _Store:
    """The only writer of `project.json`."""

    def __init__(self, folder: Path, video: Path) -> None:
        self.path = folder / PROJECT_JSON
        folder.mkdir(parents=True, exist_ok=True)
        previous = parse_project(read_text_file(self.path)) if self.path.is_file() else None
        video_path = str(video.absolute())
        self.project = replace(previous, video_path=video_path) if previous else Project(video_path)

    def activate(self, lang: str) -> None:
        """Make `lang` the language this run works on, keeping the other languages' states."""
        if lang != self.project.active_lang:
            self.project = self.project.activate(lang)
            write_text_file(self.path, render_project(self.project))

    def use_source(self, code: str, keep_script: bool) -> None:
        """Make `code`, with or without the recognised characters, the speech this run works on."""
        if (code, keep_script) != (self.project.source_lang, self.project.keep_script):
            self.project = replace(self.project, source_lang=code, keep_script=keep_script)
            write_text_file(self.path, render_project(self.project))

    def stamp(self, revision: int) -> None:
        """Record which revision of recognition made the words just written."""
        self.project = replace(self.project, recognition=revision)
        write_text_file(self.path, render_project(self.project))

    def keep_languages(self, langs: Sequence[str]) -> None:
        """Forget the states of every target language not in `langs`. When the active one is not,
        the last of `langs` takes its place."""
        project = self.project
        if project.active_lang not in langs:
            project = project.activate(langs[-1])
        parked = {code: states for code, states in project.parked.items() if code in langs}
        self.project = replace(project, parked=parked)
        write_text_file(self.path, render_project(self.project))

    def reset(self, step: Step) -> None:
        self.project = self.project.with_step(step, StepState())
        write_text_file(self.path, render_project(self.project))

    def touch(self, step: Step) -> None:
        state = replace(self.project.steps[step], updated_at_ms=_now_ms())
        self.project = self.project.with_step(step, state)
        write_text_file(self.path, render_project(self.project))

    def mark(
        self,
        step: Step,
        status: StepStatus,
        key: str,
        error: str | None = None,
        *,
        degraded: bool = False,
    ) -> None:
        state = StepState(status, _now_ms(), error, key, degraded)
        self.project = self.project.with_step(step, state)
        write_text_file(self.path, render_project(self.project))


def _plan(
    store: _Store,
    folder: Path,
    settings: Settings,
    video: str,
    only: Step | None,
    pinned: tuple[Step, ...],
) -> tuple[dict[Step, str], dict[Step, bool]]:
    """Work out every step's key and whether it is fresh, and fix `project.json` up front.

    A `pinned` step counts as fresh whatever its key and files say, and keeps its state, so what
    reads from it builds on the key its output was made under.

    A step whose key changed has the partial files a resume would trust deleted and goes back to
    pending. Its finished files stay until the step writes new ones. A step that was done but reads
    from a step that is not fresh goes back to pending too, keeping its key, so no step claims to
    be done over inputs that are out of date. Doing this before the first step runs means a run
    that stops early still leaves an honest `project.json`."""
    keys: dict[Step, str] = {}
    fresh: dict[Step, bool] = {}
    for spec in STEPS:
        held = spec.step in pinned
        if held or only not in (None, spec.step):
            # Left as it is: the step that runs reads its files, and builds its key on this one.
            state = store.project.steps[spec.step]
            keys[spec.step] = state.key or ""
            fresh[spec.step] = held or state.status is StepStatus.DONE
            continue
        key = derive_key(spec, settings, video, keys)
        keys[spec.step] = key
        state = store.project.steps[spec.step]
        outputs = spec.outputs(settings)
        if state.key != key:
            # First: a run killed below must not leave the old key over a draft that is gone.
            if state.status is not StepStatus.PENDING or state.key is not None:
                store.reset(spec.step)
            for stale in spec.partials(settings):
                (folder / stale).unlink(missing_ok=True)
            if spec.step is Step.TRANSLATE and (folder / settings.lang.files.subs).is_file():
                # An empty draft: nothing of the older translation is resumed from.
                write_text_file(folder / translate_draft(settings.lang), render_subs([]))
        fresh[spec.step] = (
            state.key == key
            and state.status is StepStatus.DONE
            and all((folder / name).is_file() for name in outputs)
            and all(fresh[need] for need in spec.needs)
        )
        if state.status is StepStatus.DONE and state.key == key and not fresh[spec.step]:
            store.mark(spec.step, StepStatus.PENDING, key)
    return keys, fresh


def _refuse(said: notices.Notice, step: Step = Step.AUDIO) -> NoReturn:
    raise PipelineError(step, said.message) from noticed(ValueError, said)


def _refuse_to_destroy(video: Path, folder: Path, settings: Settings) -> None:
    """A run writes over the files of its steps and removes some. Refuse, before anything is
    touched, when one of them is the input, or when `folder` is no project yet and holds one of
    them, which makes it the person's own."""
    steps = (n for spec in STEPS for n in (*spec.outputs(settings), *spec.partials(settings)))
    others = (
        cue_failures.failures_file(settings.lang),
        File.SUMMARY_EN.value,
        LLM_LOG,
        partial_name(File.AUDIO),
    )
    written = (*steps, *others)
    held = [name for name in dict.fromkeys(written) if (folder / name).exists()]
    if video.exists() and any(os.path.samefile(video, folder / name) for name in held):
        said = notices.RUN_INPUT_IS_OUTPUT(input=str(video), folder=str(folder))
    elif held and not (folder / PROJECT_JSON).is_file():
        said = notices.RUN_FOLDER_NOT_A_PROJECT(folder=str(folder), files=held)
    else:
        return
    _refuse(said)


def finished_languages(project: Project, folder: Path) -> list[str]:
    """The languages of the project that were ever translated to the end, the active one first.
    A later run of the same language that stopped halfway leaves its step unfinished and the
    older translation in place, and only a finished translation is exported as `.ass`."""
    return [
        lang
        for lang, states in project.languages().items()
        if states[Step.TRANSLATE].status is StepStatus.DONE
        or (folder / get_language(lang).files.ass).is_file()
    ]


def speech_key(settings: Settings, video: Path) -> str:
    """What the cues as said of `video` would be made from now: the video file, the speech models,
    the video language and the cue rules."""
    fingerprint = _video_fingerprint(video)
    keys: dict[Step, str] = {}
    for spec in STEPS:
        if spec.step in SPEECH_STEPS:
            keys[spec.step] = derive_key(spec, settings, fingerprint, keys)
    return keys[Step.SEGMENT]


def _has_translated_lines(path: Path) -> bool:
    """Whether a cue file holds translated text. One that cannot be read is taken to."""
    try:
        return any(cue.zh for cue in parse_subs(read_text_file(path)))
    except (OSError, FormatError):
        return True


def _translations_in(folder: Path) -> dict[str, str]:
    """The files in `folder` that show a translation, each with its language, read from the folder
    alone: a two-language export, or a cue file with translated lines."""
    found: dict[str, str] = {}
    for code, lang in LANGUAGES.items():
        if (folder / lang.files.ass).is_file():
            found[lang.files.ass] = code
        subs = folder / lang.files.subs
        if subs.is_file() and _has_translated_lines(subs):
            found[lang.files.subs] = code
    return found


def lost_record_refusal(folder: Path, project: Project | None) -> notices.Notice | None:
    """Why nothing may be started on `folder`: it holds a translation that its record cannot
    account for, so a run could write over it. `project` is None when the record is missing or
    damaged. A readable record is trusted, unless it replaced a damaged one and either no speech
    step has run under it or it has no state for a language the folder holds."""
    record = folder / PROJECT_JSON
    if project is not None and not was_set_aside(record):
        return None
    held = _translations_in(folder)
    if not held:
        return None
    if (
        project is not None
        and any(project.steps[step] != StepState() for step in SPEECH_STEPS)
        and set(held.values()) <= set(project.languages())
    ):
        return None
    return notices.PROJECT_RECORD_LOST(file=str(record), folder=str(folder), files=sorted(held))


def source_refusal(
    project: Project, folder: Path, source_lang: str, keep_script: bool
) -> notices.Notice | None:
    """Why a job in `source_lang` may not run on `project`: the project has a finished
    translation made from other speech, and the job would write over it. None when it may."""
    keep = keeps_script(source_lang, keep_script)
    if (source_lang, keep) == (project.source_lang, project.keep_script):
        return None
    if not finished_languages(project, folder):
        return None
    if source_lang == project.source_lang:
        return notices.JOB_SCRIPT_LOCKED()
    return notices.JOB_SOURCE_LOCKED(
        held=get_source(project.source_lang), wanted=get_source(source_lang)
    )


def save_edited_cues(folder: Path, cues: Sequence[Cue], lang: Language) -> None:
    """Store cues a person corrected in `lang`: its translated cue file, every export built from
    it, and the export step's time in `project.json`, where `lang` becomes the active language.
    The steps keep their keys, so a later run with the same settings skips them and the edits
    stay. The caller makes sure no run is using `folder`."""
    store = _Store(folder, Path(parse_project(read_text_file(folder / PROJECT_JSON)).video_path))
    store.activate(lang.code)
    write_text_file(folder / lang.files.subs, render_subs(cues))
    write_exports(folder, cues, lang, get_source(store.project.source_lang))
    store.touch(Step.EXPORT)


def _target_files(lang: Language) -> tuple[str, ...]:
    return (*astuple(lang.files), translate_draft(lang), cue_failures.failures_file(lang))


def forget_other_languages(folder: Path, parts: Sequence[Settings]) -> None:
    """Take out of the project in `folder`, if there is one, every target language that none of
    `parts` makes: its states and its files, an English summary included. The speech stays. The
    caller makes sure no run is using `folder`."""
    record = folder / PROJECT_JSON
    if not record.is_file():
        return
    langs = [settings.target_lang for settings in parts]
    kept = {parts[0].source.files.subs, parts[0].source.files.srt}
    kept.update(name for code in langs for name in _target_files(get_language(code)))
    if any(ENGLISH in settings.summary_langs for settings in parts):
        kept.add(File.SUMMARY_EN.value)
    others = {name for lang in LANGUAGES.values() for name in _target_files(lang)}
    for name in (others | {File.SUMMARY_EN.value}) - kept:
        (folder / name).unlink(missing_ok=True)
    store = _Store(folder, Path(parse_project(read_text_file(record)).video_path))
    store.keep_languages(langs)


def run(
    video: Path,
    folder: Path,
    settings: Settings,
    ports: Ports,
    *,
    progress: Callable[[Progress], None] | None = None,
    cancel: threading.Event | None = None,
    only: Step | None = None,
) -> RunReport:
    """Bring `folder` up to date for `video`. Running again with nothing changed does no work.

    With `only`, no other step runs or changes: the step is made from the files the project has,
    which the caller has checked are there.

    Raises `PipelineError` before touching anything when a file the run writes is not its own to
    write (`_refuse_to_destroy`), when the folder holds a translation its record cannot account for
    (`lost_record_refusal`), when the run's speech differs from what a finished translation was
    made from (`source_refusal`), or when the cues as said of a translated project are gone.

    Once a project holds a finished translation, its speech steps are never run again here,
    whatever changed in the models, the engine or the video file.

    A step runs when it is not done under its current key, when a file it writes is missing, or
    when a step it reads ran in this call. When the key changed, the partial files a resume would
    trust are deleted before the new key is recorded, and each finished file stays until the step
    has written its replacement. A step that stops halfway keeps its key, so the next call
    resumes it. The LLM server starts only when a step needs it, after ASR has ended, and stops
    before this function returns.
    """
    started = time.perf_counter()
    stop = cancel or threading.Event()
    _refuse_to_destroy(video, folder, settings)
    store = _Store(folder, video)
    if said := lost_record_refusal(folder, store.project if store.path.is_file() else None):
        _refuse(said)
    if said := source_refusal(store.project, folder, settings.source_lang, settings.keep_script):
        _refuse(said)
    pinned = SPEECH_STEPS if finished_languages(store.project, folder) else ()
    spoken = folder / settings.source.files.subs
    if pinned and not spoken.is_file():
        _refuse(notices.RUN_SOURCE_SUBS_MISSING(file=str(spoken)), Step.SEGMENT)
    fingerprint = _video_fingerprint(video)

    def report(step: Step, fraction: float, message: str) -> None:
        if progress:
            progress(Progress(step, fraction, message))

    reports: list[StepReport] = []
    summary_degraded = False
    notes: dict[str, int] = {}
    failures: list[translate.Failure] = []
    store.use_source(settings.source_lang, settings.keep_script)
    store.activate(settings.target_lang)
    keys, fresh = _plan(store, folder, settings, fingerprint, only, pinned)
    with ExitStack() as stack:
        opened: list[LlmSession] = []

        def llm() -> LlmSession:
            """Chat functions that open the LLM on their first call, so a step whose work is all
            cached never starts the server. A cancelled run asks nothing more, so a reply that is
            rejected over and over cannot hold the run until a part of it is stored."""

            def lazy(pick: Callable[[LlmSession], ChatFn]) -> ChatFn:
                def chat(messages: Sequence[Message], temperature: float) -> str:
                    if stop.is_set():
                        raise Cancelled("cancelled before the next request to the model")
                    if not opened:
                        opened.append(stack.enter_context(ports.open_llm(stop)))
                    return pick(opened[0])(messages, temperature)

                return chat

            def translate_for(cues: int) -> ChatFn:
                return lazy(lambda s: s.translate_for(cues) if s.translate_for else s.translate)

            return LlmSession(
                lazy(lambda s: s.translate), lazy(lambda s: s.summarize), translate_for
            )

        for spec in STEPS:
            if only not in (None, spec.step):
                continue
            key = keys[spec.step]
            if fresh[spec.step]:
                reports.append(StepReport(spec.step, False, 0.0))
                report(spec.step, 1.0, "cached")
                continue
            if stop.is_set():
                raise Cancelled("cancelled before " + spec.step.value)
            store.mark(spec.step, StepStatus.RUNNING, key)
            report(spec.step, 0.0, "")
            step_started = time.perf_counter()
            try:
                spec.body(
                    _Ctx(
                        spec.step,
                        folder,
                        video,
                        settings,
                        ports,
                        stop,
                        report,
                        llm,
                        notes,
                        failures,
                    )
                )
            except BaseException as exc:
                cancelled = stop.is_set() or isinstance(exc, KeyboardInterrupt | Cancelled)
                error = "cancelled" if cancelled else f"{type(exc).__name__}: {exc}"
                store.mark(spec.step, StepStatus.FAILED, key, error)
                if cancelled and isinstance(exc, Exception) and not isinstance(exc, Cancelled):
                    raise Cancelled(f"{spec.step.value} was cancelled") from exc
                if isinstance(exc, Exception) and not isinstance(exc, Cancelled):
                    raise PipelineError(spec.step, str(exc) or type(exc).__name__) from exc
                raise
            seconds = time.perf_counter() - step_started
            degraded = bool(notes.pop("summary_degraded", 0))
            if spec.step is Step.ASR:
                # Before the step is done: a run killed in between recognizes and stamps again.
                store.stamp(recognition.REVISION)
            store.mark(spec.step, StepStatus.DONE, key, degraded=degraded)
            if spec.step is Step.SUMMARIZE:
                _drop_old_english_summary(store.project, folder, settings)
            summary_degraded = summary_degraded or degraded
            reports.append(StepReport(spec.step, True, seconds))
            report(spec.step, 1.0, "")
    return RunReport(
        tuple(reports),
        time.perf_counter() - started,
        notes.get("edits_kept", 0),
        notes.get("edits_unmatched", 0),
        summary_degraded,
        tuple(f.cue_id for f in failures),
        tuple(f.cue_id for f in failures if f.english),
    )
