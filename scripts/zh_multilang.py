"""Evidence for translating a Mandarin talk into the ten languages after Japanese.

    python scripts/zh_multilang.py pick OUT                 # choose the sentence units, once
    python scripts/zh_multilang.py run OUT [--targets ko th] # translate them with the app's routes
    python scripts/zh_multilang.py check OUT                # write OUT/summary.tsv

OUT is the evidence folder. The Chinese is real speech: the Qwen3-ASR words of the Z0 runs
(`docs/ZH-ASR-DECISION.md`, runs e6 and e5 under `.work/zh-z0/`), converted to Traditional
characters and cut into cues by the app's own `zh_script.traditional` and `segmenter.to_cues`, as
the pipeline does. `pick` samples sentence units with a fixed seed. `run` starts the local
Qwen3-8B (one server, Idle priority, stopped on exit) and calls `translate.run` with
`CHINESE_SOURCE` and the target language, the app's route unchanged: its prompt, terms, checks,
length limits and failure policy. Only the sampled cues are translated. The cues around them keep
their text as context and are not asked for. Each rejected attempt is logged with its reason.
`check` counts the failed cues, the rejected attempts by kind, the ratio of output characters to
Chinese characters and the cues the route shows as more than one screen.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import random
import re
import statistics
import time
from collections import Counter
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import cast

from backend.core import translate
from backend.core.languages import LANGUAGES
from backend.core.line_breaks import to_screens
from backend.core.model import Cue, Segment, Word
from backend.core.segmenter import to_cues
from backend.core.source_langs import CHINESE_SOURCE
from backend.core.subtitle_io import parse_subs, read_text_file, render_subs, write_text_file
from backend.core.zh_script import traditional
from backend.llm.ask import ChatFn, json_chat
from backend.llm.client import LLM_SEED, LlmConfig
from backend.llm.local_server import NO_THINK, LlamaServer

ASSETS = Path("D:/WebProject/speech-subtitle-ai")
WORK = ASSETS / ".work/zh-z0"
SERVER = Path(os.environ["LOCALAPPDATA"]) / (
    "video-subtitle-translator/runtimes/llama.cpp-b12068-win-cuda12.4/llama-server.exe"
)
MODEL = Path(os.environ["LOCALAPPDATA"]) / (
    "video-subtitle-translator/models/qwen3-8b-q4_k_m/Qwen3-8B-Q4_K_M.gguf"
)
TALKS = {"talk": WORK / "e6/e6-q.json", "anime": WORK / "e5/e5-q.json"}
UNITS_PER_TALK = {"talk": 70, "anime": 20}
MIN_UNIT_CHARS = 8
SEED = 2512
TARGETS = ("ko", "es", "fr", "de", "pt", "it", "ru", "vi", "th", "id")
MIN_FREE_RAM_GB = 8.0
_REJECTED = re.compile(r"attempt \d+ rejected: (?:cue \d+ )?(.*)")


@cache
def app_cues(talk: str) -> tuple[Cue, ...]:
    """The cues the app makes of the talk's recognised words."""
    doc = json.loads(TALKS[talk].read_text(encoding="utf-8"))
    words = [Word(text, start, end) for text, start, end in doc["words"]]
    texts = traditional([w.text for w in words])
    words = [replace(w, text=t) for w, t in zip(words, texts, strict=True)]
    segment = Segment(
        " ".join(w.text for w in words), words[0].start_ms, words[-1].end_ms, tuple(words)
    )
    return tuple(to_cues([segment], CHINESE_SOURCE.cues, CHINESE_SOURCE.code))


def pick(out: Path) -> None:
    """One sentence unit at random from each of N equal slices of the talk's units."""
    rng = random.Random(SEED)
    chosen: dict[str, list[list[int]]] = {}
    for talk, count in UNITS_PER_TALK.items():
        cues = app_cues(talk)
        units = [
            u
            for u in translate.sentence_units(
                cues, 0, len(cues), translate.MAX_UNIT_CUES, CHINESE_SOURCE
            )
            if len("".join(c.src for c in cues[u.start : u.stop])) >= MIN_UNIT_CHARS
        ]
        edges = [round(i * len(units) / count) for i in range(count + 1)]
        rows = [units[rng.randrange(edges[i], edges[i + 1])] for i in range(count)]
        chosen[talk] = [[c.id for c in cues[u.start : u.stop]] for u in rows]
    out.mkdir(parents=True, exist_ok=True)
    (out / "units.json").write_text(json.dumps(chosen, indent=1), encoding="utf-8")
    for talk, rows in chosen.items():
        print(f"{talk}: {len(rows)} units, {sum(map(len, rows))} cues")


def _free_ram_gb() -> float:
    class Status(ctypes.Structure):
        _fields_ = [  # noqa: RUF012
            ("length", ctypes.c_ulong),
            ("load", ctypes.c_ulong),
            ("total_phys", ctypes.c_ulonglong),
            ("avail_phys", ctypes.c_ulonglong),
            ("total_page", ctypes.c_ulonglong),
            ("avail_page", ctypes.c_ulonglong),
            ("total_virtual", ctypes.c_ulonglong),
            ("avail_virtual", ctypes.c_ulonglong),
            ("avail_extended", ctypes.c_ulonglong),
        ]

    status = Status()
    status.length = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))  # type: ignore[attr-defined]
    return status.avail_phys / 2**30


def _idle_priority() -> None:
    """A child gets the priority class of an Idle parent, so the server runs at Idle too."""
    kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    if not kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x40):
        raise OSError("cannot set the Idle priority class")


class _Rejections(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.reasons: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if found := _REJECTED.search(record.getMessage()):
            self.reasons.append(found.group(1))


def _translate_talk(out: Path, chat: ChatFn, code: str, talk: str, rows: list[list[int]]) -> None:
    path = out / "runs" / f"{talk}.{code}.json"
    if path.exists():
        return
    selected = {i for row in rows for i in row}
    staged = [replace(c, zh="" if c.id in selected else c.src) for c in app_cues(talk)]
    failed: list[int] = []
    english: list[int] = []
    rejections = _Rejections()
    logging.getLogger("backend").addHandler(rejections)
    started = time.monotonic()
    try:
        result = translate.run(
            staged,
            chat,
            translate.glossary_for(CHINESE_SOURCE.code, ()),
            keep_english=True,
            lang=LANGUAGES[code],
            source=CHINESE_SOURCE,
            on_failure=lambda f: (english if f.english else failed).append(f.cue_id),
        )
    finally:
        logging.getLogger("backend").removeHandler(rejections)
    seconds = round(time.monotonic() - started, 1)
    kept = [c for c in result if c.id in selected]
    write_text_file(path, render_subs(kept))
    record = {
        "failed": failed,
        "english": english,
        "rejected": rejections.reasons,
        "seconds": seconds,
    }
    (out / "runs" / f"{talk}.{code}.log.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(
        f"{talk}.{code}: {len(kept)} cues, {len(failed)} failed, {len(english)} in English, "
        f"{seconds} s",
        flush=True,
    )


def translate_target(out: Path, chat: ChatFn, code: str) -> None:
    units = cast("dict[str, list[list[int]]]", json.loads((out / "units.json").read_text("utf-8")))
    for talk, rows in units.items():
        _translate_talk(out, chat, code, talk, rows)


def run(out: Path, targets: list[str]) -> None:
    if (free := _free_ram_gb()) < MIN_FREE_RAM_GB:
        raise SystemExit(f"only {free:.1f} GB RAM free; need {MIN_FREE_RAM_GB:g} GB")
    _idle_priority()
    (out / "runs").mkdir(parents=True, exist_ok=True)
    with LlamaServer(SERVER, MODEL, log_path=out / "llama-server.log", ctx=8192) as server:
        config = LlmConfig(
            server.base_url, "local", server.api_key, extra_body={**NO_THINK, "seed": LLM_SEED}
        )
        chat = json_chat(config)
        for code in targets:
            if _free_ram_gb() < MIN_FREE_RAM_GB:
                raise SystemExit("less than 8 GB RAM free; stopping")
            translate_target(out, chat, code)


def _kind(reason: str) -> str:
    for kind, mark in (
        ("markers", "marker"),
        ("punctuation", "only punctuation"),
        ("empty", "empty translation"),
        ("entries", "entries"),
        ("length", "far longer"),
        ("short", "far shorter"),
        ("chinese", "Chinese characters"),
        ("chinese", "still holds Chinese"),
        ("other-language", "is written in"),
        ("english", "English"),
        ("not-translated", "is not translated"),
        ("diacritics", "diacritics"),
        ("in-word", "inside a"),
        ("script", "characters"),
    ):
        if mark in reason:
            return kind
    return "other"


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def check(out: Path) -> None:
    rows = ["target\tcues\tfailed\tfailed_pct\tin_english\tempty\tratio_p50\tratio_p90\tratio_p99\t"
            "ratio_max\tmulti_screen_pct\trejected\trejected_by_kind\tseconds"]  # fmt: skip
    for code in TARGETS:
        cues: list[Cue] = []
        failed: list[int] = []
        english: list[int] = []
        rejected: list[str] = []
        ratios: list[float] = []
        seconds = 0.0
        for talk in TALKS:
            path = out / "runs" / f"{talk}.{code}.json"
            if not path.exists():
                break
            said = parse_subs(read_text_file(path))
            log = json.loads((out / "runs" / f"{talk}.{code}.log.json").read_text("utf-8"))
            pivoted = set(log.get("english", []))
            ratios += [len(c.zh) / len(c.src) for c in said if c.zh and c.id not in pivoted]
            cues += said
            failed += log["failed"] + log.get("english", [])
            english += log.get("english", [])
            rejected += log["rejected"]
            seconds += log["seconds"]
        else:
            lang = LANGUAGES[code]
            screen = CHINESE_SOURCE.toward(lang).screen
            multi = sum(len(to_screens([c], lang.wrap, screen)) > 1 for c in cues)
            kinds = Counter(map(_kind, rejected))
            rows.append(
                "\t".join(
                    str(v)
                    for v in (
                        code,
                        len(cues),
                        len(failed),
                        round(100 * len(failed) / len(cues), 1),
                        len(english),
                        sum(not c.zh for c in cues),
                        round(statistics.median(ratios), 2),
                        round(_quantile(ratios, 0.9), 2),
                        round(_quantile(ratios, 0.99), 2),
                        round(max(ratios), 2),
                        round(100 * multi / len(cues), 1),
                        len(rejected),
                        ",".join(f"{k}={n}" for k, n in kinds.most_common()),
                        round(seconds),
                    )
                )
            )
    (out / "summary.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("pick", "run", "check"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--targets", nargs="*", default=list(TARGETS), choices=TARGETS)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    out = cast("Path", args.out)
    if args.command == "pick":
        pick(out)
    elif args.command == "run":
        run(out, cast("list[str]", args.targets))
    else:
        check(out)


if __name__ == "__main__":
    main()
