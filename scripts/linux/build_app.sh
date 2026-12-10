#!/usr/bin/env bash
# Build the Linux app (an AppImage and a .deb) on 64-bit Ubuntu 22.04.
#
# Run it from anywhere:   bash scripts/linux/build_app.sh
#
# Steps: FFmpeg fetched and whisper-cli compiled from the pins in installer/linux-tools.json
# (build_media_tools.py), the backend as a PyInstaller folder (installer/sidecar.spec), then
# `tauri build`, which builds the frontend first (beforeBuildCommand in app/src-tauri/tauri.conf.json)
# and packs the AppImage and the .deb with installer/tauri.bundle.linux.conf.json. Both carry all
# three, so the app needs no FFmpeg or whisper.cpp of the system. It writes only under
# installer/build and app/src-tauri/target.
#
# Ubuntu 22.04 is the oldest system the app supports, so it is built there: a program runs on the
# glibc it was built with and on later ones. GitHub's ubuntu-22.04 runner builds every release
# (.github/workflows/linux-bundle.yml); nobody on the project has built it on a Linux PC.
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

[ "$(uname -s)" = "Linux" ] || fail "this script builds for Linux and this is $(uname -s)"
[ "$(uname -m)" = "x86_64" ] || fail "a 64-bit Intel or AMD PC is needed; this one reports $(uname -m)"
need node "install Node.js 22"
need npm "install Node.js 22"
need uv "install it from https://docs.astral.sh/uv/"
need cargo "install Rust from https://rustup.rs, then open a new terminal"
need cmake "sudo apt install cmake"
need git "sudo apt install git"
need patchelf "sudo apt install patchelf"
pkg-config --exists webkit2gtk-4.1 || fail "the WebKitGTK headers are missing: sudo apt install libwebkit2gtk-4.1-dev (docs/LINUX.md lists every package)"

echo "1/4 Fetching FFmpeg and building whisper-cli from the pinned sources ..."
uv run --no-project --python 3.11 python "$ROOT/scripts/linux/build_media_tools.py"

echo "2/4 Packing the backend with PyInstaller ..."
cd "$ROOT"
rm -rf "$BUILD/pyi" "$BUILD/pyi-work" "$BUILD/backend"
mkdir -p "$BUILD/backend"
uv sync --group build --locked
uv run --group build pyinstaller installer/sidecar.spec --noconfirm \
  --distpath "$BUILD/pyi" --workpath "$BUILD/pyi-work"
[ -x "$BUILD/pyi/vst-backend/vst-backend" ] || fail "PyInstaller did not produce vst-backend/vst-backend"
cp -a "$BUILD/pyi/vst-backend/." "$BUILD/backend/"

echo "3/4 Installing the frontend packages ..."
npm --prefix "$ROOT/app" ci

echo "4/4 Building the frontend, the app, the AppImage and the .deb ..."
cd "$ROOT/app"
# The bundler takes AppRun, linuxdeploy and linuxdeploy-plugin-appimage from its tool folder,
# which is $XDG_CACHE_HOME/tauri, and downloads them only when they are missing; the plugin's
# appimagetool fetches the AppImage runtime unless LDAI_RUNTIME_FILE names one. Both would come
# from names whose files can be replaced, so pin_bundler_tools.py puts SHA-256-checked files of
# fixed releases there first and fails the build when the bundler downloaded anything anyway.
TOOLS_CACHE="$BUILD/bundler-cache"
uv run --no-project --python 3.11 python "$ROOT/scripts/linux/pin_bundler_tools.py" seed --cache "$TOOLS_CACHE"
# linuxdeploy, which packs the AppImage, is itself an AppImage; APPIMAGE_EXTRACT_AND_RUN runs it
# without FUSE. NO_STRIP keeps it from stripping the backend: a PyInstaller program carries its
# archive after the ELF part, which strip would cut off.
TAURI_LOG="$BUILD/tauri-build.log"
XDG_CACHE_HOME="$TOOLS_CACHE" LDAI_RUNTIME_FILE="$TOOLS_CACHE/tauri/runtime-x86_64" \
  APPIMAGE_EXTRACT_AND_RUN=1 NO_STRIP=true \
  npx tauri build --verbose --bundles appimage,deb --config ../installer/tauri.bundle.linux.conf.json 2>&1 \
  | tee "$TAURI_LOG"

BUNDLE="$ROOT/app/src-tauri/target/release/bundle"
APPIMAGE="$(find "$BUNDLE/appimage" -maxdepth 1 -name '*.AppImage' | head -n 1)"
DEB="$(find "$BUNDLE/deb" -maxdepth 1 -name '*.deb' | head -n 1)"
[ -n "$APPIMAGE" ] || fail "no AppImage was produced under $BUNDLE/appimage"
[ -n "$DEB" ] || fail "no .deb was produced under $BUNDLE/deb"
uv run --no-project --python 3.11 python "$ROOT/scripts/linux/pin_bundler_tools.py" verify \
  --cache "$TOOLS_CACHE" --log "$TAURI_LOG" --appimage "$APPIMAGE"

echo
echo "AppImage: $APPIMAGE"
echo ".deb: $DEB"
