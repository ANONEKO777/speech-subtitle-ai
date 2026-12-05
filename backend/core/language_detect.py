"""Which language a video is spoken in, guessed from a few short pieces of its audio.

Whisper names the language of an audio piece before it transcribes (`whisper-cli -dl`), with a
probability. The video is sampled, not read through: `SAMPLE_COUNT` pieces of `SAMPLE_S` seconds
spread over its length, so the answer arrives in a few seconds however long the talk is. The pieces
are short on purpose. A talk that changes language every few seconds (a speaker and an
interpreter) puts both languages in one 30 s piece and Whisper names only one of them, so 5 s
pieces are what make a Japanese and English talk show both. `scripts/p24c_detect_table.py` measures
the choices below on real videos; the numbers are in `docs/SPEC.md` section 5.0.

Whisper names a language for any sound, so a piece counts only when the voice activity detector
also finds speech in it: chord music and noise are named English at 0.7 and the detector hears no
speech in them.

Chinese is a second question, asked only for a caller that can offer it (`with_chinese`): `decide`
answers about Japanese and English alone, as it did before Chinese was a source language.

The module only turns the pieces' tags into an answer. Cutting the audio, running Whisper and
measuring the speech are passed in, so a test can give it fake ones.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from backend.core.source_langs import CHINESE, MIXED_SOURCE

SAMPLE_COUNT = 24
SAMPLE_S = 5.0
MIN_PROBABILITY = 0.5
"""A piece whose language Whisper names with less probability than this is left out. This filters
silence (Whisper names it English at 0.37) and a piece it cannot place, not music or noise."""
MIN_SPEECH_S = 0.5
"""A piece counts only when at least this many seconds of it is speech (Silero VAD). Measured on
5 s pieces that Whisper names with 0.5 or more: chord music and pink noise hold 0 s of speech, ring
tones at most 0.3 s, and a pause inside a real talk 0 s, while the sparsest spoken piece of a real
talk held 0.4 s."""
MIN_PIECES = 3
"""Fewer pieces than this with a clear language is too little to say anything. A 15 s video has
three."""
MIN_MIXED_PIECES = 12
"""A talk is called mixed only from this many clear pieces, so that one stray piece of a short
video cannot do it."""
MIXED_SHARE = 0.15
"""The smaller language holds at least this share of the clear pieces: the talk uses both."""
SURE_SHARE = 0.9
"""The larger language holds at least this share of the clear pieces: one language, and sure."""

LANGUAGES = tuple(member.code for member in MIXED_SOURCE.members)
"""The two languages `decide` tells apart: the members of the mixed source, in its order."""
CHINESE_SHARE = 0.5
"""Chinese is named when it holds more than this share of the pieces that are clear in Japanese,
English or Chinese. No source language holds Chinese and another one, so it has to be the larger
part of the talk. Whisper large-v3 turbo also names Cantonese `zh` (91 of 92 pieces of read
Cantonese), so a Cantonese talk is answered as Chinese."""


@dataclass(frozen=True, slots=True)
class Heard:
    """What Whisper named for one piece of audio: a language code and how probable it found it."""

    code: str
    probability: float


@dataclass(frozen=True, slots=True)
class Sample:
    start_s: float
    heard: Heard
    speech_s: float

    def clear_in(self, languages: Sequence[str]) -> bool:
        """Whether the piece counts when the question is which of `languages` is spoken."""
        return (
            self.heard.code in languages
            and self.heard.probability >= MIN_PROBABILITY
            and self.speech_s >= MIN_SPEECH_S
        )


@dataclass(frozen=True, slots=True)
class Detection:
    """The answer: `code` is a source language code (`en`, `ja`, `ja+en`, and `zh` from
    `with_chinese`) or None when the video holds too little speech to say. `confidence` is the
    share of clear pieces in the language that spoke most, and `shares` the share of each language
    that was asked about."""

    code: str | None
    confidence: float
    shares: tuple[tuple[str, float], ...]
    clear: int
    samples: tuple[Sample, ...]

    @property
    def sure(self) -> bool:
        """Whether a person who chose another language should be told. A talk in both languages
        is called mixed from `MIXED_SHARE`, so it is always sure."""
        return self.code is not None and (
            self.code == MIXED_SOURCE.code or self.confidence >= SURE_SHARE
        )


def sample_starts(
    duration_s: float, count: int = SAMPLE_COUNT, length_s: float = SAMPLE_S
) -> list[float]:
    """Where each piece starts: the centres are spaced evenly over the video. A video shorter than
    `count` pieces gets as many whole pieces as fit, and one shorter than a piece gets one at 0."""
    pieces = min(count, int(duration_s // length_s))
    if pieces <= 0:
        return [0.0]
    return [
        max(0.0, min((index + 0.5) / pieces * duration_s - length_s / 2, duration_s - length_s))
        for index in range(pieces)
    ]


def decide(samples: Sequence[Sample]) -> Detection:
    """One language when nearly every clear piece is in it, both when the smaller one holds
    `MIXED_SHARE` or more of at least `MIN_MIXED_PIECES`, and None when fewer than `MIN_PIECES`
    are clear (a piece is clear when it holds speech and Whisper names its language)."""
    clear = [sample.heard.code for sample in samples if sample.clear_in(LANGUAGES)]
    kept = tuple(samples)
    if len(clear) < MIN_PIECES:
        return Detection(None, 0.0, (), len(clear), kept)
    shares = tuple((code, clear.count(code) / len(clear)) for code in LANGUAGES)
    main, share = max(shares, key=lambda item: item[1])
    if len(clear) >= MIN_MIXED_PIECES and min(value for _, value in shares) >= MIXED_SHARE:
        return Detection(MIXED_SOURCE.code, share, shares, len(clear), kept)
    return Detection(main, share, shares, len(clear), kept)


def with_chinese(found: Detection) -> Detection:
    """`found`, read again for a caller that can also offer Chinese. The answer is Chinese when
    Chinese holds more than `CHINESE_SHARE` of the clear pieces. When it holds less than
    `MIXED_SHARE` the answer is `found` unchanged. In between, a Japanese or English answer keeps
    its name, but its share is counted against the Chinese pieces too, so it is no longer sure."""
    asked = (*LANGUAGES, CHINESE)
    clear = [sample.heard.code for sample in found.samples if sample.clear_in(asked)]
    if len(clear) < MIN_PIECES:
        return found
    shares = tuple((code, clear.count(code) / len(clear)) for code in asked)
    chinese = dict(shares)[CHINESE]
    if chinese > CHINESE_SHARE:
        return Detection(CHINESE, chinese, shares, len(clear), found.samples)
    if chinese < MIXED_SHARE or found.code not in LANGUAGES:
        return found
    return replace(found, confidence=dict(shares)[found.code], shares=shares, clear=len(clear))


Cut = Callable[[Sequence[float], float], list[Path]]
"""Cuts the pieces that start at the given seconds and last the given seconds, as wav files."""
Name = Callable[[Sequence[Path]], list[Heard]]
"""Names the language of each wav file, in order."""
Measure = Callable[[Sequence[Path]], list[float]]
"""Measures the seconds of speech in each wav file, in order."""


def detect(duration_s: float, cut: Cut, name: Name, measure: Measure) -> Detection:
    starts = sample_starts(duration_s)
    wavs = cut(starts, SAMPLE_S)
    heard = name(wavs)
    speech = measure(wavs)
    if not len(heard) == len(speech) == len(starts):
        raise ValueError(
            f"{len(heard)} languages and {len(speech)} speech lengths for {len(starts)} pieces"
        )
    pieces = zip(starts, heard, speech, strict=True)
    return decide([Sample(start, tag, seconds) for start, tag, seconds in pieces])
