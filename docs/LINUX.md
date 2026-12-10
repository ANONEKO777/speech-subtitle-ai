# The Linux app

Status: **nobody on the project has a Linux PC.** The Linux app is built and tried only on GitHub's
`ubuntu-22.04` runners, which have no GPU, no screen and no person looking ("What the runner
proves" below). No one has installed it on a real Linux desktop, run it on a real graphics card or
measured its speed. Treat it as a first build and report what you find.

The app carries its backend, FFmpeg and `whisper-cli`, so the first-run wizard downloads only the
models and the other runtimes, as on Windows.

## What is supported

- 64-bit x86 Linux (`x86_64`) with glibc 2.35 or later: Ubuntu 22.04 or later, Debian 12 or later,
  or another distribution of the same age. Every program in the app is checked on the runner not to
  need a newer glibc. 64-bit ARM Linux is not supported: the program stops at start with one
  sentence that says so.
- Two files on each release:
  - `Yimu_<version>_amd64.deb` for Debian, Ubuntu and their derivatives. `sudo apt install
    ./Yimu_<version>_amd64.deb` installs it with the libraries it needs.
  - `Yimu_<version>_amd64.AppImage` for other distributions. It carries its own WebKitGTK and GTK.
    Make it executable (`chmod +x`) and run it. It needs FUSE 2 (`libfuse2` on Ubuntu 22.04,
    `libfuse2t64` on Ubuntu 24.04). Without FUSE, run it with `--appimage-extract-and-run`.
- The GPU stages run on **Vulkan**, which NVIDIA, AMD and Intel drivers provide. Install the
  Vulkan driver of your graphics card (`mesa-vulkan-drivers` for AMD and Intel, the proprietary
  driver for NVIDIA) and the loader `libvulkan1`. The `.deb` asks for the loader.
- The profiles are the Windows ones: 24 GB (from 16 GB of video memory), 8 GB (from 7 GB) and CPU.
  The app reads the video memory of an NVIDIA card with `nvidia-smi` and of an AMD card from
  `/sys/class/drm`. An Intel GPU, or a card it cannot read, starts on the CPU profile; choose a GPU
  profile on the profile page if you know your card holds it.
- On the CPU, the app uses a `whisper-cli` without the Vulkan library and the llama.cpp CPU build,
  so a PC without a Vulkan driver still runs.

Not available:

- Saving a cloud API key. The settings page refuses with a plain sentence, as on a Mac. Use the
  local model (the default) or Ollama.
- The app icon color page. It is hidden on Linux.
- An `.rpm`. Fedora and openSUSE users run the AppImage.

## Corresponding source

The release holds `Yimu_<version>_linux-sources.zip`: FFmpeg at the commit the build is pinned to,
BtbN's build scripts at their commit, the source of every library FFmpeg links, whisper.cpp at its
tag, and in `ubuntu/` the Ubuntu 22.04 source packages (`.dsc` and the files it lists, each checked
against its SHA-256) of the system libraries copied into the AppImage, and in `gcc-runtime/` the Red
Hat source packages of the two GCC runtime libraries that numpy's wheel brings into the backend, in
the AppImage and in the `.deb`: `libgfortran` (GPL-3.0-or-later with the GCC Runtime Library
Exception, from `gcc-libraries-8.3.1-2.1.1.el7.src.rpm`) and `libquadmath` (LGPL-2.1-or-later, which
has no exception, from `gcc-4.8.5-44.el7.src.rpm`). The libraries are matched to those packages by
their ELF build id, which `installer/source-pins.json` pins, together with the SHA-256 of each
source package. `scripts/release_sources.py` collects it on the runner that builds the AppImage, so
the versions are the ones inside it, and stops the job if numpy ever carries another build of either
library. `scripts/check_release_files.py` refuses a release whose zip does not match its
`sources.json`. The `.deb` carries none of the Ubuntu libraries; their source is your
distribution's. Not in the zip: the compiler and C library of the build, and the Python and Rust
packages named by the app's lock files. The Windows app has numpy's OpenBLAS library with
libgfortran linked in statically and no libquadmath, and the Mac app (Apple silicon) takes numpy's
wheel that uses Accelerate and carries neither library.

## Removing the app

- A `.deb`: `sudo apt remove yimu`. The package keeps no settings of its own, so `purge` does the same.
- An AppImage: delete the file you downloaded.

Neither removes your data. Delete `~/.local/share/video-subtitle-translator` for that, and the models
folder or the projects you put somewhere else yourself. The app does not read `XDG_DATA_HOME`. The window's own small settings, such as the language, are
kept by WebKitGTK, by Tauri's default under the app's identifier, in
`~/.local/share/app.videosubtitletranslator` and `~/.cache/app.videosubtitletranslator`. That is read
from the code and has not been checked on a Linux system.

## Updating

The app checks GitHub for a new release as on Windows and installs nothing until you click.

- The **AppImage** replaces itself: the updater checks the new AppImage's signature and writes it
  over the file you started. The file must be writable by you. Restart the app afterwards.
- The **`.deb`** downloads the new `.deb`, checks its signature and installs it with
  `pkexec dpkg -i`, which asks for your password.

`latest.json` names the AppImage as `linux-x86_64` and the `.deb` as `linux-x86_64-deb`, the two
keys the Tauri 2 updater looks up for each kind of install. The runner proves the AppImage path
with the updater library on a stand-in file. The `.deb` path has not been tried: it needs a
desktop session with a password prompt.

## What is installed where

| Where | Holds |
|---|---|
| `/usr/bin/video-subtitle-translator`, `/usr/lib/Yimu/` | the app and its resources, after a `.deb` install |
| inside the AppImage, `usr/lib/Yimu/` | the same resources |
| `~/.local/share/video-subtitle-translator/` | settings, models, the downloaded runtimes, logs |

The `.deb` also installs `/usr/share/doc/yimu/copyright`. The data folder follows `VST_USER_DATA` when it is set. The resources are:

| Folder | Holds |
|---|---|
| `backend/` | the Python backend, packed by PyInstaller |
| `ffmpeg/`, `lib/` | `ffmpeg` and `ffprobe`, and their shared libraries |
| `runtimes/whispercpp-b5454-linux-vulkan/` | `whisper-cli` with Vulkan |
| `runtimes/whispercpp-b5454-linux-cpu/` | the same `whisper-cli` without the Vulkan library |

FFmpeg is BtbN's LGPL shared build of the same FFmpeg commit as the Windows installer, pinned by
SHA-256 in `installer/linux-tools.json`. It has no GPL or nonfree part and no x264, so burned-in
video uses its OpenH264 encoder. `whisper-cli` is built from whisper.cpp `b5454` on the runner with
the Vulkan backend and every CPU variant of ggml. `scripts/linux/build_media_tools.py` does both and
refuses an FFmpeg whose configure line changes. The notices are in `installer/THIRD_PARTY-linux.md`,
which the app carries as `THIRD_PARTY.md`.

The window is drawn by WebKitGTK. It plays videos through GStreamer, so an H.264 MP4 needs the
system's GStreamer plugins for it (`gstreamer1.0-plugins-good` and `gstreamer1.0-libav` on Ubuntu).
Playback in the window has not been tried. Burned subtitles use the fonts fontconfig finds: Noto
Sans CJK for Chinese, Japanese and Korean (`fonts-noto-cjk` on Ubuntu), Liberation Sans or DejaVu
Sans for Latin and Cyrillic, and Noto Sans Thai for Thai. The window says so when a font is missing.

Thai subtitles may break inside a word. Where to break a Thai line comes from the ICU library's word dictionary, which the app reads from Windows (`icu.dll`) and macOS (`libicucore`) and does not read from Linux (`backend/core/thai_words.py`), so on Linux a Thai line breaks wherever its letters allow. The letters stay readable, and a line may end inside a word. The app does not load a Linux ICU because its function names carry the library's version number (`ubrk_open_70`) and nobody on the project can try it on a real Linux system.

## What the runner proves

`.github/workflows/linux-bundle.yml` runs on every tag and on each pull request that touches the
app or the release files. On an `ubuntu-22.04` runner it:

1. Builds FFmpeg and `whisper-cli` from the pins, the backend, and the AppImage and `.deb`. The
   programs the AppImage is packed with (AppRun, linuxdeploy, linuxdeploy-plugin-appimage and the
   AppImage runtime) come from the fixed releases and SHA-256 values in
   `installer/linux-bundler-tools.json` (`scripts/linux/pin_bundler_tools.py`). The build fails if
   the bundler downloads anything else or if the AppImage does not start with the pinned runtime.
2. Opens the AppImage and checks that every program and library in it needs glibc 2.35 at most,
   that FFmpeg has OpenH264 and no GPL part, and that both `whisper-cli` copies start.
3. Starts the packaged backend as the app does, asks `/api/health` and `/api/hardware`, installs
   the three runtimes the first-run wizard downloads, and runs llama.cpp and `whisper-cli` on
   Vulkan. The runner has no GPU, so Vulkan is Mesa's lavapipe, which runs on the CPU.
4. Starts the AppImage under Xvfb, waits for its window and its backend, and saves a screenshot.
5. Installs the `.deb` with `apt` on a clean Ubuntu 22.04, checks its files the same way, and
   starts it the same way.
6. Signs the AppImage with a throwaway key and lets the app's updater code replace a stand-in
   AppImage with it.

The screenshots and logs are the `linux-proof` artifact of the run.

It does not prove: anything on a real GPU, the speed or memory of any profile, Wayland, a
distribution other than Ubuntu 22.04, the `.deb` update, video playback in the window, or that a
person can finish the first-run wizard on Linux.

## Build the app yourself

On Ubuntu 22.04 (x86_64):

```bash
sudo apt-get install libwebkit2gtk-4.1-dev libgtk-3-dev libsoup-3.0-dev librsvg2-dev \
  libayatana-appindicator3-dev build-essential pkg-config cmake git file patchelf libfuse2
# plus Rust (rustup), Node 22 and uv
bash scripts/linux/build_app.sh
```

It writes the AppImage to `app/src-tauri/target/release/bundle/appimage/` and the `.deb` to
`app/src-tauri/target/release/bundle/deb/`. The first run downloads about 330 MB (FFmpeg and the
LunarG Vulkan SDK, both checked by SHA-256) and compiles whisper.cpp.
