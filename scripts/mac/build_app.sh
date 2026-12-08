#!/usr/bin/env bash
# Build the Mac app (Yimu.app) and its disk image on this Mac.
#
# Run it from anywhere:   bash scripts/mac/build_app.sh
#
# Steps: FFmpeg and whisper-cli compiled from the pinned sources (build_media_tools.sh), the
# backend as a PyInstaller folder (installer/sidecar.spec), then `tauri build`, which builds the
# frontend first (beforeBuildCommand in app/src-tauri/tauri.conf.json) and packs the app, then the
# dmg (disk_image.py). The app carries all three, so it needs no Homebrew program to run. The app
# is signed ad hoc (signingIdentity "-"): no Apple account is needed, and it opens on this Mac and,
# after the approval steps in docs/MACOS.md, on another one. It needs no sudo and writes only under
# installer/build and app/src-tauri/target.
#
# Run on GitHub's Apple-silicon runner (.github/workflows/mac-bundle.yml), not on a person's Mac.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BUILD="$ROOT/installer/build"

fail() {
  echo "error: $*" >&2
  exit 1
}

need() {
  command -v "$1" >/dev/null 2>&1 || fail "$1 was not found: $2"
}

[ "$(uname -s)" = "Darwin" ] || fail "this script builds for macOS and this is $(uname -s)"
[ "$(uname -m)" = "arm64" ] || fail "an Apple-silicon Mac is needed; this one reports $(uname -m)"
xcode-select -p >/dev/null 2>&1 || fail "the Xcode command line tools are missing: run  xcode-select --install"
need node "install it with  brew install node"
need npm "install it with  brew install node"
need uv "install it with  brew install uv"
need cargo "install Rust from https://rustup.rs, then open a new terminal"
need cmake "install it with  brew install cmake"
need pkg-config "install it with  brew install pkgconf"

echo "1/6 Building FFmpeg and whisper-cli from the pinned sources (once; this takes a while) ..."
bash "$ROOT/scripts/mac/build_media_tools.sh"

echo "2/6 Packing the backend with PyInstaller ..."
cd "$ROOT"
rm -rf "$BUILD/pyi" "$BUILD/pyi-work" "$BUILD/backend"
mkdir -p "$BUILD/backend"
uv sync --group build --locked
uv run --group build pyinstaller installer/sidecar.spec --noconfirm \
  --distpath "$BUILD/pyi" --workpath "$BUILD/pyi-work"
[ -x "$BUILD/pyi/vst-backend/vst-backend" ] || fail "PyInstaller did not produce vst-backend/vst-backend"
cp -a "$BUILD/pyi/vst-backend/." "$BUILD/backend/"

echo "3/6 Installing the frontend packages ..."
npm --prefix "$ROOT/app" ci

echo "4/6 Building the frontend and the app (the first run compiles Rust and takes a while) ..."
cd "$ROOT/app"
npx tauri build --bundles app --config ../installer/tauri.bundle.mac.conf.json

BUNDLE="$ROOT/app/src-tauri/target/release/bundle"
[ -d "$BUNDLE/macos" ] || fail "tauri build left no $BUNDLE/macos folder; read its output above"
APP="$(find "$BUNDLE/macos" -maxdepth 1 -name '*.app' | head -n 1)"
[ -n "$APP" ] || fail "no .app was produced under $BUNDLE/macos"

# What an installed copy updates itself from. Packed here, not by `createUpdaterArtifacts`, which
# needs the signing key in the build; release.yml signs it in a job that builds nothing. Without
# COPYFILE_DISABLE tar adds ._ files, which would break the signature of the unpacked app.
UPDATE="$APP.tar.gz"
COPYFILE_DISABLE=1 tar --no-xattrs -czf "$UPDATE" -C "$BUNDLE/macos" "$(basename "$APP")"

# Not Tauri's dmg bundle: with CI=true it leaves the Finder window unarranged.
echo "5/6 Packing the disk image ..."
cd "$ROOT"
VERSION="$(uv run --no-project --python 3.11 python "$ROOT/scripts/version.py")"
DMG="$BUNDLE/dmg/$(basename "$APP" .app)_${VERSION}_aarch64.dmg"
rm -rf "$BUNDLE/dmg"
uv run --locked --only-group dmg python "$ROOT/scripts/mac/disk_image.py" build --app "$APP" --out "$DMG"

echo "6/6 Checking the signature and the programs inside the app ..."
uv run --no-project --python 3.11 python "$ROOT/scripts/mac/check_bundle.py" --app "$APP"

echo
echo "App: $APP"
echo "Disk image: $DMG"
echo "Update archive: $UPDATE"
