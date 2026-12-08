"""Record that a change to speech recognition was looked at.

    python scripts/recognition_ledger.py accept --why "<reason>"

The digest covers what decides the words and the cues of a talk as said: the engine and cue code,
the audio, VAD and cue steps of the pipeline, each video language's cue rules, script and engine,
the shipped speech models and the speech golden files. `tests/test_recognition_revision.py` fails
while the newest row of `tests/recognition_ledger.json` does not match it and
`backend.core.recognition.REVISION`.

If a video recognized before the change would get different words or cues, raise REVISION first.
Either way, `accept` appends one row that says why.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import sys
import tokenize
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.core import recognition  # noqa: E402
from backend.core.source_langs import SOURCES  # noqa: E402

LEDGER = ROOT / "tests" / "recognition_ledger.json"
CODE = (
    "backend/engines/*.py",
    "backend/core/segmenter.py",
    "backend/core/unspaced.py",
    "backend/core/vad.py",
    "backend/core/audio.py",
    "backend/core/zh_script.py",
)
PIPELINE = "backend/core/pipeline.py"
PIPELINE_NAMES = ("_vad", "_asr", "_segment", "MIXED_CUT", "UNSPACED_CUT")
REGISTRY = "backend/manager/registry.json"
SPEECH_MODELS = ("asr", "aligner", "vad")
GOLDEN = "tests/golden"

Row = dict[str, Any]

_LAYOUT = {tokenize.COMMENT, tokenize.NL, tokenize.ENDMARKER}
_BARE = {tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT}


def tokens(source: str) -> list[str]:
    """The program without its layout and comments, the same on every Python version. Since 3.12
    an f-string arrives in parts, so it is put together again."""
    found: list[str] = []
    lines = source.splitlines(keepends=True)
    inside = 0
    begun = (0, 0)
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        kind = tokenize.tok_name[token.type]
        if kind == "FSTRING_START":
            begun = begun if inside else token.start
            inside += 1
        elif kind == "FSTRING_END":
            inside -= 1
            if not inside:
                (first, left), (last, right) = begun, token.end
                part = lines[first - 1 : last]
                part[-1] = part[-1][:right]
                part[0] = part[0][left:]
                found.append("STRING " + "".join(part))
        elif not inside and token.type not in _LAYOUT:
            found.append(kind if token.type in _BARE else f"{kind} {token.string}")
    return found


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _pipeline_parts(source: str) -> Sequence[object]:
    found: dict[str, list[str]] = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef):
            name = node.name
        elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        else:
            continue
        if name in PIPELINE_NAMES:
            found[name] = tokens((ast.get_source_segment(source, node) or "") + "\n")
    if missing := sorted(set(PIPELINE_NAMES) - found.keys()):
        raise ValueError(f"{PIPELINE} no longer defines {missing}; update PIPELINE_NAMES")
    return [[name, found[name]] for name in PIPELINE_NAMES]


def _language_parts() -> Sequence[object]:
    return [
        [
            code,
            asdict(source.cues),
            source.script.key if source.script else None,
            source.engine,
            [member.code for member in source.members],
        ]
        for code, source in sorted(SOURCES.items())
    ]


def _model_parts(root: Path) -> Sequence[object]:
    models = cast("list[Row]", json.loads(_text(root / REGISTRY))["models"])
    return sorted(
        [model["id"], model["version"], model["sha256"]]
        for model in models
        if model["kind"] in SPEECH_MODELS
    )


def _golden_files(root: Path) -> list[Path]:
    names = {"chunks.json", "segments.json", *(s.files.subs for s in SOURCES.values())}
    return [path for path in (root / GOLDEN).rglob("*.json") if path.name in names]


def digest(root: Path) -> str:
    """The digest of what decides recognition in the repository at `root`. The video languages
    are read from the imported code, the rest from the files."""

    def named(paths: Sequence[Path]) -> list[tuple[str, Path]]:
        return sorted((path.relative_to(root).as_posix(), path) for path in paths)

    code = [path for pattern in CODE for path in root.glob(pattern)]
    material = {
        "code": [[name, tokens(_text(path))] for name, path in named(code)],
        "pipeline": _pipeline_parts(_text(root / PIPELINE)),
        "languages": _language_parts(),
        "models": _model_parts(root),
        "golden": [[name, _text(path)] for name, path in named(_golden_files(root))],
    }
    text = json.dumps(material, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.blake2b(text.encode("ascii"), digest_size=16).hexdigest()


def read_ledger(path: Path) -> list[Row]:
    return cast("list[Row]", json.loads(_text(path))) if path.is_file() else []


def _accepted(rows: Sequence[Row], now: str, revision: int) -> bool:
    return bool(rows) and (rows[-1]["digest"], rows[-1]["revision"]) == (now, revision)


def problem(rows: Sequence[Row], now: str, revision: int) -> str | None:
    """What is wrong with the ledger for the digest `now` at `revision`, or None."""
    revisions = [row["revision"] for row in rows]
    if revisions != sorted(revisions):
        return f"the revisions in {LEDGER.name} go down: {revisions}"
    if _accepted(rows, now, revision):
        return None
    return (
        f"Recognition code, a speech model or a speech golden file changed (digest {now}). If a "
        "video recognized before this change would get different words or cues, raise REVISION "
        "in backend/core/recognition.py. Then, either way, run "
        '`python scripts/recognition_ledger.py accept --why "<reason>"`.'
    )


def accept(path: Path, why: str, now: str, revision: int) -> bool:
    """Append the row for `now` at `revision`, unless the newest row already is that. Returns
    whether a row was added."""
    rows = read_ledger(path)
    if _accepted(rows, now, revision):
        return False
    if rows and revision < rows[-1]["revision"]:
        raise ValueError(f"REVISION {revision} is below the ledger's {rows[-1]['revision']}")
    rows.append({"revision": revision, "digest": now, "why": why, "date": date.today().isoformat()})
    text = json.dumps(rows, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return True


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The ledger of changes to speech recognition.")
    parser.add_argument("command", choices=["accept"])
    parser.add_argument("--why", required=True, help="why the revision does or does not rise")
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    args = parser.parse_args(argv)
    why = args.why.strip()
    if not why:
        parser.error("--why must say something")
    try:
        added = accept(args.ledger, why, digest(ROOT), recognition.REVISION)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"added a row to {args.ledger}" if added else "already accepted, nothing added")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
