from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType

from backend.core.languages import DEFAULT_CODE

SCHEMA_VERSION = 1
DEFAULT_SOURCE = "en"
"""The language a talk is spoken in unless the project says otherwise. A code from
`backend.core.source_langs`."""


class FormatError(ValueError):
    """A subtitle or project file could not be parsed, or a value cannot be written to one."""


def _check_ms(name: str, value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative int of milliseconds, got {value!r}")


def _check_span(start_ms: int, end_ms: int) -> None:
    _check_ms("start_ms", start_ms)
    _check_ms("end_ms", end_ms)
    if end_ms < start_ms:
        raise ValueError(f"end_ms {end_ms} is before start_ms {start_ms}")


def _check_text(name: str, text: str) -> None:
    if "\r" in text:
        raise ValueError(f"{name} contains a carriage return: {text!r}")
    if text and any(line != line.strip() or not line for line in text.split("\n")):
        raise ValueError(
            f"{name} has a blank line or a line with leading/trailing whitespace: {text!r}"
        )
    try:
        text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{name} contains a lone surrogate at index {exc.start}") from exc


@dataclass(frozen=True, slots=True)
class Word:
    """One recognised word. `lang` is the language it was recognised as, set only for a talk in two
    languages; None means the one language of the project."""

    text: str
    start_ms: int
    end_ms: int
    lang: str | None = None

    def __post_init__(self) -> None:
        _check_span(self.start_ms, self.end_ms)


@dataclass(frozen=True, slots=True)
class Segment:
    """One ASR result. `words` is None when the engine gives no word timestamps."""

    text: str
    start_ms: int
    end_ms: int
    words: tuple[Word, ...] | None = None

    def __post_init__(self) -> None:
        _check_span(self.start_ms, self.end_ms)


@dataclass(frozen=True, slots=True)
class Cue:
    """One subtitle entry. `src` is what was said, in the language `lang`, and `zh` is the
    translation, empty until the cue is translated. `lang` is the spoken language of this cue, so
    a talk that changes language can say so cue by cue."""

    id: int
    start_ms: int
    end_ms: int
    src: str
    zh: str = ""
    lang: str = DEFAULT_SOURCE

    def __post_init__(self) -> None:
        if type(self.id) is not int or self.id < 0:
            raise ValueError(f"id must be a non-negative int, got {self.id!r}")
        _check_span(self.start_ms, self.end_ms)
        _check_text("src", self.src)
        _check_text("zh", self.zh)
        if not self.lang:
            raise ValueError("lang is empty")


class Step(StrEnum):
    AUDIO = "audio"
    VAD = "vad"
    ASR = "asr"
    SEGMENT = "segment"
    TRANSLATE = "translate"
    EXPORT = "export"
    SUMMARIZE = "summarize"


LANG_STEPS = (Step.TRANSLATE, Step.EXPORT, Step.SUMMARIZE)
"""The steps whose outputs belong to one target language. Every other step is the same for all."""

SPEECH_STEPS = tuple(step for step in Step if step not in LANG_STEPS)
"""The steps that turn the video into the cues as said."""


class StepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class StepState:
    status: StepStatus = StepStatus.PENDING
    updated_at_ms: int | None = None
    error: str | None = None
    key: str | None = None
    """The cache key of the run this state describes. `done` means the outputs match it."""
    degraded: bool = False
    """The step finished, but with output the reader should not trust as normal."""

    def __post_init__(self) -> None:
        if self.updated_at_ms is not None:
            _check_ms("updated_at_ms", self.updated_at_ms)
        if (self.error is not None) != (self.status is StepStatus.FAILED):
            raise ValueError("error is set if and only if status is failed")


Migration = Callable[[dict[str, object]], dict[str, object]]

_MIGRATIONS: dict[int, Migration] = {}


def _lang_states(states: Mapping[Step, StepState]) -> Mapping[Step, StepState]:
    return MappingProxyType({step: states.get(step, StepState()) for step in LANG_STEPS})


@dataclass(frozen=True, slots=True)
class Project:
    """`steps` holds the state of every step for the language the project was last worked on,
    `active_lang`. The states of the language steps of every other language wait in `parked`, so
    one project keeps a translation per language and a change of language loses none."""

    video_path: str
    steps: Mapping[Step, StepState] = field(default_factory=dict[Step, StepState])
    schema_version: int = SCHEMA_VERSION
    active_lang: str = DEFAULT_CODE
    parked: Mapping[str, Mapping[Step, StepState]] = field(
        default_factory=dict[str, Mapping[Step, StepState]]
    )
    source_lang: str = DEFAULT_SOURCE
    """The language the talk is spoken in. The cue files, the ASR and every step after it are
    built for it."""
    keep_script: bool = False
    """The Chinese characters were kept as recognized. Only a source with a script conversion
    sets it."""
    recognition: int = 0
    """The revision of speech recognition (`backend.core.recognition`) that made the words, 0 when
    none was recorded."""

    def __post_init__(self) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(
                f"schema_version {self.schema_version} is not the current {SCHEMA_VERSION}; "
                "run Project.migrate on the raw data first"
            )
        if not self.video_path:
            raise ValueError("video_path is empty")
        if self.recognition < 0:
            raise ValueError(f"recognition must not be negative, got {self.recognition}")
        steps: dict[Step, StepState] = {step: self.steps.get(step, StepState()) for step in Step}
        object.__setattr__(self, "steps", MappingProxyType(steps))
        parked = {
            lang: _lang_states(states)
            for lang, states in self.parked.items()
            if lang != self.active_lang
        }
        object.__setattr__(self, "parked", MappingProxyType(parked))

    def with_step(self, step: Step, state: StepState) -> Project:
        return replace(self, steps={**self.steps, step: state})

    def state(self, step: Step, lang: str) -> StepState:
        """The state of `step` as it stands for the target language `lang`."""
        if step not in LANG_STEPS or lang == self.active_lang:
            return self.steps[step]
        return self.parked.get(lang, _lang_states({}))[step]

    def activate(self, lang: str) -> Project:
        """Make `lang` the active language, parking the language steps of the one it replaces."""
        if lang == self.active_lang:
            return self
        parked = {
            **self.parked,
            self.active_lang: _lang_states(self.steps),
        }
        incoming = parked.pop(lang, _lang_states({}))
        steps = {**self.steps, **incoming}
        return replace(self, steps=steps, active_lang=lang, parked=parked)

    def without_running(self) -> Project:
        """The project as it stands when no run works on it. A step recorded as `running` is
        `pending` again, with its key, so that the next run takes it up where its files stopped."""

        def idle(states: Mapping[Step, StepState]) -> dict[Step, StepState]:
            return {
                step: replace(state, status=StepStatus.PENDING)
                if state.status is StepStatus.RUNNING
                else state
                for step, state in states.items()
            }

        return replace(
            self,
            steps=idle(self.steps),
            parked={lang: idle(states) for lang, states in self.parked.items()},
        )

    def languages(self) -> dict[str, Mapping[Step, StepState]]:
        """The language steps of every language that has any state, the active one first."""
        found = {self.active_lang: _lang_states(self.steps)}
        found.update(self.parked)
        return found

    @staticmethod
    def migrate(raw: Mapping[str, object]) -> dict[str, object]:
        version = raw.get("schema_version")
        if version is None:
            raise FormatError("project has no schema_version")
        if type(version) is not int or version < 1:
            raise FormatError(f"schema_version must be a positive int, got {version!r}")
        if version > SCHEMA_VERSION:
            raise FormatError(
                f"project schema_version {version} is newer than supported {SCHEMA_VERSION}"
            )
        data = dict(raw)
        while version < SCHEMA_VERSION:
            data = _MIGRATIONS[version](data)
            version += 1
            data["schema_version"] = version
        return data
