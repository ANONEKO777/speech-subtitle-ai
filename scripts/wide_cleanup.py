"""Counts for the clean-up of the wide targets (`docs/wide-target-cleanup-evidence.md`).

    python scripts/wide_cleanup.py endings BEFORE [AFTER]  # Korean speech level, cue by cue
    python scripts/wide_cleanup.py saved SWARM             # the clean-up on the saved outputs

BEFORE and AFTER each hold one `<sample>.json` (cues) and `<sample>.log.json` (the ids that failed
or fell back to English) per Korean sample. A cue that has no Korean of the model's own is left out.
SWARM is the evidence folder that holds the runs of the three features. `saved` sends each cue
through `translate.clean_line`, as the app does, and exits with 1 if a cue is emptied or loses
anything but what `_TAKEN` and `_PARTICLE` name, patterns of its own and not the lists of the code.
In a worktree, set PYTHONPATH to it: the virtual environment of the main checkout imports the
backend of that checkout, and then every count is of the wrong code.
It also lists the cues that still start with a sound of the wider `_SOUND`, and the Thai cues that
still hold a polite particle.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from backend.core import translate
from backend.core.languages import LANGUAGES
from backend.core.model import Cue
from backend.core.source_langs import CHINESE_SOURCE, JAPANESE_SOURCE, SourceLanguage
from backend.core.subtitle_io import parse_subs, read_text_file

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


_MARKS = r"[\s,，、.。…—–\-]*"
_TAKEN = {
    "ko": "[음아]",
    "es": "eh",
    "fr": "euh|heu|eh",
    "de": "ähm?",
    "pt": "hum|eh",
    "it": "ehm|eh",
    "ru": "эмм?",
    "vi": "ừm|à",
    "th": "เอ่อ|อืม|อ๋อ",
    "id": "eh",
}
_SOUND = {
    "ko": "[음아어흠]|으음",
    "es": "e[hm]+|mm+|ah",
    "fr": "euh+|heu|eh|hum|ah",
    "de": "ä+h*m*|eh|hm+|öhm?|ah",
    "pt": "eh+|hum+|ah|ã+h?",
    "it": "e+h+m*|uhm|mm+|ah",
    "ru": "э+м*|хм+|м+",
    "vi": "ừm*|ờm?|à|hừm",
    "th": "เอ่อ|อืม+|อ๋อ|เออ|อ่า",
    "id": "e+h*m*|hm+|ah",
}


def _saved(swarm: Path, code: str) -> Iterator[tuple[str, SourceLanguage, Cue]]:
    """Each saved cue with a translation: the feature it is from and the source it was said in."""
    mandarin = swarm / "ZH/multilang/runs"
    japanese = json.loads((swarm / "P25/units.json").read_text("utf-8"))["full"]
    asked = {cue_id for unit in japanese for cue_id in unit["ids"]}
    files = (
        ("zh", CHINESE_SOURCE, mandarin / f"talk.{code}.json"),
        ("zh", CHINESE_SOURCE, mandarin / f"anime.{code}.json"),
        ("mixed", JAPANESE_SOURCE, swarm / f"MIXED/multilang/runs/{code}.json"),
        ("ja", JAPANESE_SOURCE, swarm / f"P25/runs/full/direct.{code}.json"),
    )
    for name, source, path in files:
        for cue in parse_subs(read_text_file(path)):
            other = name == "mixed" and cue.lang != "ja"
            if cue.zh not in ("", cue.src) and not other and (name != "ja" or cue.id in asked):
                yield name, source, cue


_PARTICLE = re.compile(r"\s*(?:ครับ|ค่ะ)[\s.…!?]*\Z")
_POLITE_THAI = re.compile("ครับ|ค่ะ|คะ(?!แนน)")


def _only_taken(code: str, before: str, after: str) -> bool:
    """Whether `after` is `before` with a sound off its start and at most a new first capital, or a
    Thai cue with a particle off its end."""
    if code == "th" and _PARTICLE.sub("", before) == after:
        return True
    lost = len(before) - len(after)
    return (
        re.fullmatch(rf"(?:{_MARKS}(?:{_TAKEN[code]}){_MARKS})+", before[:lost], re.I) is not None
        and before[lost:].casefold() == after.casefold()
        and sum(a != b for a, b in zip(before[lost:], after, strict=True)) <= 1
    )


def saved(swarm: Path) -> int:
    wrong = 0
    for code in _TAKEN:
        lang = LANGUAGES[code]
        cues = Counter[str]()
        cleaned = Counter[str]()
        left: list[str] = []
        began = 0
        starts = re.compile(rf"\W*(?:{_SOUND[code]})(?=[\s,，、.。…—–]|\Z)", re.IGNORECASE)
        for name, source, cue in _saved(swarm, code):
            route = source.toward(lang)
            glossary = translate.glossary_for(source.code, ())
            before = cue.zh
            after = translate.clean_line(lang, before, cue.src, route, glossary)
            cues[name] += 1
            began += starts.match(before) is not None
            if after != before:
                cleaned[name] += 1
                if not after or not _only_taken(code, before, after):
                    wrong += 1
                    print(f"WRONG {code} {name} {cue.id}: {before!r} -> {after!r}")
            if starts.match(after):
                left.append(f"{name} {cue.id}")
            if code == "th" and _POLITE_THAI.search(before):
                state = "still in" if _POLITE_THAI.search(after) else "taken out of"
                print(f"particle {state} {name} {cue.id}")
        print(
            f"{code}: cues {dict(cues)}, {began} start with a sound, "
            f"cleaned {dict(cleaned)}, still start with one {left}"
        )
    print(f"{wrong} cues emptied or changed beyond a sound or a particle")
    return 1 if wrong else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)
    korean = commands.add_parser("endings")
    korean.add_argument("before", type=Path)
    korean.add_argument("after", type=Path, nargs="?")
    commands.add_parser("saved").add_argument("swarm", type=Path)
    args = parser.parse_args()
    if args.command == "saved":
        raise SystemExit(saved(args.swarm))
    endings(args.before, args.after)


if __name__ == "__main__":
    main()
