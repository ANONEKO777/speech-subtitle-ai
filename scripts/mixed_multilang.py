"""Evidence for translating a talk in Japanese and English into the targets after Traditional
Chinese.

    python scripts/mixed_multilang.py pick OUT                   # choose the units, once
    python scripts/mixed_multilang.py run OUT [--targets ko th]  # translate them
    python scripts/mixed_multilang.py check OUT                  # write OUT/summary.tsv

OUT is the evidence folder. The text is real speech: the words Qwen3-ASR recognised in the P23b run
of the Kirby talk (a Japanese speaker and an English interpreter), each with the language the
recogniser gave it, cut into cues by the app's own `segmenter.to_mixed_cues` and the cue rules of
each member, as the pipeline's segment step does. `pick` takes as many sentence units of Japanese
as of English, with a fixed seed. `run` starts the local Qwen3-8B (one server, Idle priority,
stopped on exit) and calls `translate.run` with `MIXED_SOURCE` and the target language, the app's
route unchanged. Only the sampled cues are translated; the cues around them keep their text as
context. `check` counts, for each half of the sample, the failed cues, the rejected attempts by
kind, the ratio of output characters to source characters and the cues shown on more than one
screen.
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
import threading
import time
from collections import Counter
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import cast

from backend.core import translate
from backend.core.artifacts import parse_words
from backend.core.languages import LANGUAGES
from backend.core.line_breaks import to_screens
from backend.core.model import Cue, Segment
from backend.core.segmenter import to_mixed_cues
from backend.core.source_langs import ENGLISH, JAPANESE, MIXED_SOURCE
from backend.core.subtitle_io import parse_subs, read_text_file, render_subs, write_text_file
from backend.llm.ask import ChatFn, json_chat
from backend.llm.client import LLM_SEED, LlmConfig
from backend.llm.local_server import NO_THINK, LlamaServer

WORDS = Path.home() / (
    ".claude/orchestrate/video-subtitle-translator/swarm/P23b/kirby.vst/segments.json"
)
SERVER = Path(os.environ["LOCALAPPDATA"]) / (
    "video-subtitle-translator/runtimes/llama.cpp-b12068-win-cuda12.4/llama-server.exe"
)
MODEL = Path(os.environ["LOCALAPPDATA"]) / (
    "video-subtitle-translator/models/qwen3-8b-q4_k_m/Qwen3-8B-Q4_K_M.gguf"
)
UNITS_PER_HALF = 80
MIN_UNIT_CHARS = {JAPANESE: 8, ENGLISH: 16}
SEED = 2612
TARGETS = ("zh-CN", "en", "ko", "es", "fr", "de", "pt", "it", "ru", "vi", "th", "id")
HALVES = (JAPANESE, ENGLISH)
MIN_FREE_RAM_GB = 8.0
RAM_WAIT_S = 1800
ABORT_FREE_RAM_GB = 2.0
_REJECTED = re.compile(
    r"cues? (\d+)(?:-\d+)?(?: in English)? attempt \d+ rejected: (?:cue \d+ )?(.*)"
)


@cache
def app_cues() -> tuple[Cue, ...]:
    """The cues the app makes of the talk's recognised words."""
    words = parse_words(WORDS.read_text(encoding="utf-8"))
    segment = Segment(
        " ".join(w.text for w in words), words[0].start_ms, words[-1].end_ms, tuple(words)
    )
    rules = {member.code: member.cues for member in MIXED_SOURCE.members}
    return tuple(to_mixed_cues([segment], rules))


def pick(out: Path) -> None:
    """One sentence unit at random from each of N equal slices of the units of each language."""
    rng = random.Random(SEED)
    cues = app_cues()
    units = translate.sentence_units(cues, 0, len(cues), translate.MAX_UNIT_CUES, MIXED_SOURCE)
    chosen: dict[str, list[list[int]]] = {}
    for half in HALVES:
        own = [
            u
            for u in units
            if cues[u.start].lang == half
            and len("".join(c.src for c in cues[u.start : u.stop])) >= MIN_UNIT_CHARS[half]
        ]
        edges = [round(i * len(own) / UNITS_PER_HALF) for i in range(UNITS_PER_HALF + 1)]
        rows = [own[rng.randrange(edges[i], edges[i + 1])] for i in range(UNITS_PER_HALF)]
        chosen[half] = [[c.id for c in cues[u.start : u.stop]] for u in rows]
    out.mkdir(parents=True, exist_ok=True)
    (out / "units.json").write_text(json.dumps(chosen, indent=1), encoding="utf-8")
    counts = ", ".join(f"{k} {sum(c.lang == k for c in cues)}" for k in HALVES)
    print(f"talk: {len(cues)} cues, {counts}")
    for half, rows in chosen.items():
        print(f"{half}: {len(rows)} units, {sum(map(len, rows))} cues")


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
        self.reasons: list[tuple[int, str]] = []
        """The first cue of the batch and the reason. A batch holds one language only."""

    def emit(self, record: logging.LogRecord) -> None:
        if found := _REJECTED.search(record.getMessage()):
            self.reasons.append((int(found.group(1)), found.group(2)))


def translate_target(out: Path, chat: ChatFn, code: str) -> None:
    path = out / "runs" / f"{code}.json"
    if path.exists():
        return
    units = cast("dict[str, list[list[int]]]", json.loads((out / "units.json").read_text("utf-8")))
    selected = {i for rows in units.values() for row in rows for i in row}
    staged = [replace(c, zh="" if c.id in selected else c.src) for c in app_cues()]
    failed: list[int] = []
    english: list[int] = []
    rejections = _Rejections()
    logging.getLogger("backend").addHandler(rejections)
    started = time.monotonic()
    try:
        result = translate.run(
            staged,
            chat,
            translate.glossary_for(MIXED_SOURCE.code, ()),
            keep_english=True,
            lang=LANGUAGES[code],
            source=MIXED_SOURCE,
            on_failure=lambda f: (english if f.english else failed).append(f.cue_id),
        )
    finally:
        logging.getLogger("backend").removeHandler(rejections)
    seconds = round(time.monotonic() - started, 1)
    kept = [c for c in result if c.id in selected]
    write_text_file(path, render_subs(kept))
    record = {
        "started": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - seconds)),
        "failed": failed,
        "english": english,
        "rejected": rejections.reasons,
        "seconds": seconds,
    }
    (out / "runs" / f"{code}.log.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(
        f"{code}: {len(kept)} cues, {len(failed)} failed, {len(english)} in English, {seconds} s",
        flush=True,
    )


def _wait_for_ram() -> None:
    deadline = time.monotonic() + RAM_WAIT_S
    while (free := _free_ram_gb()) < MIN_FREE_RAM_GB:
        if time.monotonic() > deadline:
            raise SystemExit(f"only {free:.1f} GB RAM free; need {MIN_FREE_RAM_GB:g} GB")
        time.sleep(30)


class _LowestRam(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.lowest = _free_ram_gb()
        self.done = threading.Event()

    def run(self) -> None:
        while not self.done.wait(5):
            self.lowest = min(self.lowest, _free_ram_gb())
            if self.lowest < ABORT_FREE_RAM_GB:
                print(f"free RAM fell to {self.lowest:.1f} GB; stopping", flush=True)
                os._exit(3)


def run(out: Path, targets: list[str]) -> None:
    """One server for each target, started only when 8 GB of RAM are free, so the prompt cache of
    one target never holds the memory another needs. The server has two CPU threads, as the
    operator's rule for model runs says, and reads the model file instead of mapping it, which
    keeps about 4 GB of RAM free. The model runs on the GPU either way, so its replies are the
    same."""
    _idle_priority()
    os.environ["LLAMA_ARG_THREADS"] = "2"
    os.environ["LLAMA_ARG_LOAD_MODE"] = "none"
    (out / "runs").mkdir(parents=True, exist_ok=True)
    for code in targets:
        if (out / "runs" / f"{code}.json").exists():
            continue
        _wait_for_ram()
        watch = _LowestRam()
        watch.start()
        log = out / f"llama-server.{code}.log"
        with LlamaServer(SERVER, MODEL, log_path=log, ctx=8192) as server:
            config = LlmConfig(
                server.base_url, "local", server.api_key, extra_body={**NO_THINK, "seed": LLM_SEED}
            )
            translate_target(out, json_chat(config), code)
        watch.done.set()
        print(f"{code}: lowest free RAM {watch.lowest:.1f} GB", flush=True)


def _kind(reason: str) -> str:
    for kind, mark in (
        ("markers", "marker"),
        ("punctuation", "only punctuation"),
        ("empty", "empty translation"),
        ("entries", "entries"),
        ("length", "far longer"),
        ("short", "far shorter"),
        ("kana", "kana"),
        ("kanji", "kanji"),
        ("taiwan-wording", "Taiwan wording"),
        ("other-language", "is written in"),
        ("still-english", "still English"),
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


def _limit(code: str, half: str) -> float:
    lang = LANGUAGES[code]
    density = MIXED_SOURCE.toward(lang).of(half).density or lang.density
    return density.max_per_en_char


def _half_row(code: str, half: str, cues: list[Cue], log: dict[str, list[int]]) -> list[object]:
    ids = {c.id for c in cues}
    failed = [i for i in log["failed"] + log["english"] if i in ids]
    pivoted = set(log["english"])
    ratios = [len(c.zh) / len(c.src) for c in cues if c.zh and c.id not in pivoted]
    lang = LANGUAGES[code]
    screen = MIXED_SOURCE.toward(lang).screen
    multi = sum(len(to_screens([c], lang.wrap, screen)) > 1 for c in cues)
    p90 = _quantile(ratios, 0.9)
    return [
        code,
        half,
        len(cues),
        len(failed),
        round(100 * len(failed) / len(cues), 1),
        sum(i in pivoted for i in failed),
        sum(not c.zh for c in cues),
        sum(c.zh == c.src for c in cues),
        round(statistics.median(ratios), 2),
        round(p90, 2),
        round(_quantile(ratios, 0.99), 2),
        round(max(ratios), 2),
        _limit(code, half),
        round(1.5 * p90, 2),
        round(100 * multi / len(cues), 1),
    ]


def check(out: Path) -> None:
    rows = ["target\thalf\tcues\tfailed\tfailed_pct\tin_english\tempty\tsame_as_source\tratio_p50\t"
            "ratio_p90\tratio_p99\tratio_max\tlimit\tp90_x1.5\tmulti_screen_pct\trejected\t"
            "rejected_by_kind\tseconds"]  # fmt: skip
    lang_of = {c.id: c.lang for c in app_cues()}
    for code in TARGETS:
        path = out / "runs" / f"{code}.json"
        if not path.exists():
            continue
        said = parse_subs(read_text_file(path))
        log = json.loads((out / "runs" / f"{code}.log.json").read_text("utf-8"))
        for half in HALVES:
            part = [c for c in said if c.lang == half]
            reasons = [reason for first, reason in log["rejected"] if lang_of[first] == half]
            kinds = Counter(map(_kind, reasons))
            row = _half_row(code, half, part, log)
            tail = [
                len(reasons),
                ",".join(f"{k}={n}" for k, n in kinds.most_common()),
                round(log["seconds"]) if half == HALVES[0] else "",
            ]
            rows.append("\t".join(str(v) for v in (*row, *tail)))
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
