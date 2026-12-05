#!/usr/bin/env bash
# Build the FFmpeg, ffprobe and whisper-cli that go inside the Mac app (build_media_tools.py), with
# the meson and ninja versions that installer/mac-tools.json pins. They are fetched into uv's cache
# and installed nowhere else.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

pin() {
  sed -n "s/.*\"$1\": *\"\([0-9][0-9.]*\)\".*/\1/p" "$ROOT/installer/mac-tools.json" | head -n 1
}

MESON="$(pin meson)"
NINJA="$(pin ninja)"
[ -n "$MESON" ] && [ -n "$NINJA" ] || {
  echo "error: installer/mac-tools.json pins no meson or ninja version" >&2
  exit 1
}

exec uv run --no-project --python 3.11 --with "meson==$MESON" --with "ninja==$NINJA" \
  python "$ROOT/scripts/mac/build_media_tools.py" "$@"
