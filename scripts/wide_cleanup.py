"""Counts for the clean-up of the wide targets (`docs/wide-target-cleanup-evidence.md`).

    python scripts/wide_cleanup.py endings BEFORE [AFTER]  # Korean speech level, cue by cue

BEFORE and AFTER each hold one `<sample>.json` (cues) and `<sample>.log.json` (the ids that failed
or fell back to English) per Korean sample. A cue that has no Korean of the model's own is left out.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path

KOREAN_SAMPLES = ("zh-talk", "zh-anime", "ja", "mixed")
_SENTENCE = re.compile(r"(?<=[.?!…])\s+")
_STOP = re.compile(r"[.?!…][\"'”’)]*\Z")
_TRAILING_MARKS = re.compile(r"[^\w]+\Z")
_FORMAL = re.compile(r"(?:니다|니까|시오)\Z")
_POLITE = re.compile(r"(?:요|죠)\Z")
_NOT_AN_ENDING = re.compile(r"(?:보다|까지|인해|통해|위해|대해|는지|은지|을지)\Z")
_PLAIN_BEFORE_A_STOP = re.compile(
    r"(?:[다야어아여해돼지네까군자라래걸게냐니음임함됨데줘봐와워려겨져셔쳐]|구나|거든|는가|은가)\Z"
)
_PLAIN_WITH_NO_STOP = re.compile(
    r"(?:다|거야|이야|[겠었았했됐][어지]|거지|구나|냐|는가|[을할일]까)\Z"
)


def speech_level(sentence: str) -> str:
    """formal (합니다), polite (해요), plain (한다, 해, 거야), open (the cue ends inside a sentence)
    or other (the last word is not Hangul)."""
    word = _TRAILING_MARKS.sub("", sentence)
    if not re.search(r"[가-힣]\Z", word):
        return "other"
    if _FORMAL.search(word):
        return "formal"
    if _POLITE.search(word):
        return "polite"
    if _NOT_AN_ENDING.search(word):
        return "open"
    plain = _PLAIN_BEFORE_A_STOP if _STOP.search(sentence) else _PLAIN_WITH_NO_STOP
    return "plain" if plain.search(word) else "open"


def levels(text: str) -> list[str]:
    return [speech_level(s) for s in _SENTENCE.split(text.replace("\n", " ").strip()) if s]


def _korean(folder: Path, sample: str) -> dict[int, str]:
    log = json.loads((folder / f"{sample}.log.json").read_text("utf-8"))
    skip = {*log["english"], *log["failed"]}
    cues = json.loads((folder / f"{sample}.json").read_text("utf-8"))["cues"]
    return {cue["id"]: cue["zh"] for cue in cues if cue["id"] not in skip}


def _count(folder: Path) -> tuple[int, int, Counter[str]]:
    total: Counter[str] = Counter()
    cues = plain_cues = 0
    for sample in KOREAN_SAMPLES:
        found = {cue_id: levels(text) for cue_id, text in _korean(folder, sample).items()}
        ends = Counter(level for each in found.values() for level in each)
        plain = [cue_id for cue_id, each in found.items() if "plain" in each]
        print(f"{folder.name} {sample}: {len(found)} cues, sentences {dict(ends)}, plain {plain}")
        total += ends
        cues += len(found)
        plain_cues += len(plain)
    print(f"{folder.name} total: {plain_cues} of {cues} cues have a plain ending, {dict(total)}")
    return plain_cues, cues, total


def endings(before: Path, after: Path | None) -> None:
    first = _count(before)
    if after is None:
        return
    second = _count(after)
    p, q = first[0] / first[1], second[0] / second[1]
    error = math.sqrt(p * (1 - p) / first[1] + q * (1 - q) / second[1])
    print(f"plain cues {p:.2%} -> {q:.2%}, drop {p - q:+.2%}, two standard errors {2 * error:.2%}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)
    korean = commands.add_parser("endings")
    korean.add_argument("before", type=Path)
    korean.add_argument("after", type=Path, nargs="?")
    args = parser.parse_args()
    endings(args.before, args.after)


if __name__ == "__main__":
    main()
