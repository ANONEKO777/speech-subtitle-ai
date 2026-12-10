"""Translating chosen lines of a finished translation again, when a person asks for it.

Each line is asked for on its own, with the prompt, glossary, neighbouring lines and checks the
translate step gives it. The chats sample with a seed of this request from the first attempt on,
so a line that failed every attempt of the run, or one the person did not like, can come back
different. A line whose replies all fail the checks keeps its text. The caller saves the new
texts as a person's correction, so undo, the edited mark, later reruns and the exports treat
them as one.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from enum import StrEnum

from backend.core import term_fix, translate
from backend.core.model import Cue, Step
from backend.core.notices import Notice, notices_of
from backend.core.pipeline import Cancelled, LlmSession, Progress, Settings
from backend.core.translate import TranslationError
from backend.llm.ask import RETRY_TEMPERATURE, ChatFn
from backend.llm.client import Message

log = logging.getLogger(__name__)


class LineResult(StrEnum):
    CHANGED = "changed"
    SAME = "same"
    """The reply that passed the checks is the text the line already has."""
    KEPT = "kept"
    """Every reply failed the checks, so the line is as it was."""
    NOT_DONE = "not_done"
    """The model stopped answering and the line is as it was. The first of these lines was asked
    for and failed; the ones after it were never asked."""


@dataclass(frozen=True, slots=True)
class Line:
    id: int
    result: LineResult
    error: str = ""
    notices: tuple[Notice, ...] = ()


@dataclass(frozen=True, slots=True)
class Outcome:
    lines: tuple[Line, ...]
    terms: term_fix.FixReport | None = None
    """What the term lists that are on fixed in the lines that changed."""

    @property
    def changed(self) -> bool:
        return any(line.result is LineResult.CHANGED for line in self.lines)


class UnknownLines(ValueError):
    """Ids that are not lines of the translation."""


def _drawn(chat: ChatFn, cancel: threading.Event) -> ChatFn:
    """`chat` sampling from the first attempt on, which stops before a request once cancelled."""

    def ask(messages: Sequence[Message], temperature: float) -> str:
        if cancel.is_set():
            raise Cancelled("cancelled before the next request to the model")
        return chat(messages, max(temperature, RETRY_TEMPERATURE))

    return ask


def translate_lines(
    cues: Sequence[Cue],
    ids: Sequence[int],
    llm: LlmSession,
    settings: Settings,
    *,
    seed: int,
    cancel: threading.Event,
    progress: Callable[[int, int], None] = lambda done, cue: None,
) -> tuple[list[Cue], Outcome]:
    """`cues` with the lines `ids` translated again into `settings.lang` with `settings.glossary`,
    and what became of each. `progress(done, cue)` hears of each line once it is settled. Raises
    `UnknownLines` before any request when an id is not a line of `cues`. When the model fails
    after some line was settled, the lines already done are returned and the rest are `NOT_DONE`;
    when it fails at the first line, the failure is raised."""
    at = {cue.id: index for index, cue in enumerate(cues)}
    if unknown := [i for i in ids if i not in at]:
        raise UnknownLines(f"no lines with the ids {unknown}")
    session = llm.reseed(seed) if llm.reseed else llm
    chat = _drawn(session.translate, cancel)
    pick = session.translate_for

    def chat_for(size: int) -> ChatFn:
        return _drawn(pick(size), cancel) if pick else chat

    # Only the line asked for may be empty, or the run would translate the others too. The
    # model never sees a neighbour's translation, only its source, so any text holds the place.
    held = [cue if cue.zh else replace(cue, zh=cue.src) for cue in cues]
    fixed = list(cues)
    lines: list[Line] = []
    wanted = list(dict.fromkeys(ids))
    for done, cue_id in enumerate(wanted, start=1):
        index = at[cue_id]
        blank = [*held[:index], replace(cues[index], zh=""), *held[index + 1 :]]
        try:
            made = translate.run(
                blank,
                chat,
                settings.glossary,
                lang=settings.lang,
                source=settings.source,
                chat_for=chat_for,
            )
        except TranslationError as exc:
            lines.append(Line(cue_id, LineResult.KEPT, str(exc), notices_of(exc)))
        except Exception as exc:
            if not lines or cancel.is_set() or isinstance(exc, Cancelled):
                raise
            log.warning("the model failed at line %d: %s", cue_id, exc)
            lines.extend(Line(rest, LineResult.NOT_DONE, str(exc)) for rest in wanted[done - 1 :])
            break
        else:
            zh = made[index].zh
            same = zh == cues[index].zh
            lines.append(Line(cue_id, LineResult.SAME if same else LineResult.CHANGED))
            fixed[index] = replace(cues[index], zh=zh)
        progress(done, cue_id)
    return fixed, Outcome(tuple(lines))


def _fix_terms(cues: list[Cue], outcome: Outcome, llm: LlmSession, settings: Settings) -> Outcome:
    """`outcome` with the fixes and suggestions the term lists that are on make in the lines that
    changed, as after a whole translation (`term_fix`)."""
    entries = [e for e in settings.glossary if e.listed]
    changed = {line.id for line in outcome.lines if line.result is LineResult.CHANGED}
    if not entries or not changed:
        return outcome
    report = term_fix.correct(
        cues,
        entries,
        llm.translate_for(term_fix.BATCH_LINES) if llm.translate_for else llm.translate,
        settings.lang,
        settings.source.toward(settings.lang),
        auto=True,
        only=changed,
    )
    return replace(outcome, terms=report) if report.fixes else outcome


def run(
    read: Callable[[], list[Cue]],
    save: Callable[[list[Cue]], None],
    open_llm: Callable[[threading.Event], AbstractContextManager[LlmSession]],
    settings: Settings,
    ids: Sequence[int],
    *,
    seed: int,
    cancel: threading.Event,
    progress: Callable[[Progress, int, int, int], None],
) -> Outcome:
    """Translate the lines `ids` of the translation `read` gives again and `save` the cues when
    any line changed. Nothing is saved when the run is cancelled or fails."""
    cues = read()
    total = len(dict.fromkeys(ids))
    progress(Progress(Step.TRANSLATE, 0.0, "opening the model"), 0, total, -1)
    try:
        with open_llm(cancel) as llm:
            fixed, outcome = translate_lines(
                cues,
                ids,
                llm,
                settings,
                seed=seed,
                cancel=cancel,
                progress=lambda done, cue: progress(
                    Progress(Step.TRANSLATE, done / total), done, total, cue
                ),
            )
            outcome = _fix_terms(fixed, outcome, llm, settings)
            fixed = term_fix.apply(fixed, outcome.terms) if outcome.terms else fixed
    except Exception as exc:
        if cancel.is_set() and not isinstance(exc, Cancelled):
            raise Cancelled("retranslate was cancelled") from exc
        raise
    if cancel.is_set():
        raise Cancelled("retranslate was cancelled")
    if outcome.changed:
        save(fixed)
    return outcome
