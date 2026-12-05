"""Stands in for whisper-cli and CrispASR on Windows, taking only the files the real programs can
open: a file named in plain ASCII, either whole or below the working folder without a `..`."""

import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    pairs = list(zip(argv, argv[1:], strict=False))
    reads = [value for flag, value in pairs if flag in ("-m", "-am", "-f")]
    writes = [value for flag, value in pairs if flag == "-of"]
    for name in [*reads, *writes]:
        path = Path(name)
        usable = name.isascii() and ".." not in path.parts
        if not usable or not (path.is_file() if name in reads else path.parent.is_dir()):
            print(f"error: cannot open {name!r}", file=sys.stderr)
            return 3
    if "-dl" in argv:
        for _ in (value for flag, value in pairs if flag == "-f"):
            print("whisper: auto-detected language: en (p = 0.990000)", file=sys.stderr)
    if "-nt" in argv:
        print("ggml_cuda_init: CUDA0")
    span = {"from": 0, "to": 500}
    word = {"text": " hello", "offsets": span}
    said = {"transcription": [{"offsets": span, "tokens": [word], "words": [word]}]}
    for base in writes:
        Path(f"{base}.json").write_text(json.dumps(said), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
