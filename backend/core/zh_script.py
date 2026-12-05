"""The characters a Chinese talk is written in: Traditional, with no change of wording.

Both speech engines write Simplified characters for most speech, a Taiwanese speaker's included
(`docs/ZH-ASR-DECISION.md`), so the recognised text is converted before the cues are made.
OpenCC's `s2tw` maps characters to the forms Taiwan writes and has no table of regional
vocabulary. It also writes 臺 for 台, where Taiwan mostly writes 台, so a 台 the recogniser wrote
stays 台. The converter picks between the Traditional forms of one Simplified character (髮 or 發)
by the words around it, so the words of a talk are converted as one run of text and then cut
apart again.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import accumulate, pairwise
from typing import Protocol


class _Converter(Protocol):
    def convert(self, input_text: str) -> str: ...


@cache
def _converter() -> _Converter:
    """Made on first use: loading the dictionaries takes a moment no other talk should pay."""
    from opencc_purepy import OpenCC

    return OpenCC("s2tw")


def _keep_tai(source: str, converted: str) -> str:
    return "".join(
        "台" if before == "台" and after == "臺" else after
        for before, after in zip(source, converted, strict=True)
    )


def traditional(texts: Sequence[str]) -> list[str]:
    """`texts`, consecutive pieces of one run of speech, in Traditional characters. Each piece
    keeps its length: the dictionaries map a character or a word to one of the same length."""
    whole = "".join(texts)
    converted = _keep_tai(whole, _converter().convert(whole))
    bounds = accumulate((len(text) for text in texts), initial=0)
    return [converted[start:end] for start, end in pairwise(bounds)]


@dataclass(frozen=True, slots=True)
class Conversion:
    """How the recognised text of a language is rewritten. `key` names the rule in the cache key
    of the cues, so a change of the rule cuts the talk again."""

    key: str
    convert: Callable[[Sequence[str]], list[str]]


TRADITIONAL = Conversion("opencc-s2tw-keep-tai", traditional)
