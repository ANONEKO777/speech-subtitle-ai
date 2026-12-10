# Third-party components of the Mac app

Yimu is free software under the GNU Affero General Public License, version 3 or later (AGPL-3.0-or-later). The full text is in `LICENSE`, next to this file.

**Source code of this application:** https://github.com/ANONEKO777/speech-subtitle-ai

If you use a modified copy of this program over a network, AGPL section 13 requires you to offer its users the source of your modified version.

The app holds the app shell, the front end, the backend (a PyInstaller build of the Python code), FFmpeg and `whisper-cli`. The files named here are in the app's `Contents/Resources` folder. The app holds no model files. It downloads models and the other speech and language runtimes after install, from the sources listed below.

## FFmpeg (LGPL-2.1-or-later), bundled

The `ffmpeg` folder holds `ffmpeg` and `ffprobe`. The app starts them as separate processes and does not link them.

- Copyright (c) the FFmpeg developers. Licensed under the GNU Lesser General Public License, version 2.1 or later.
- Built from source for this app, without `--enable-gpl` and without `--enable-nonfree`. It has no x264 and no x265. Burned-in video uses the H.264 encoder of macOS (VideoToolbox).
- FFmpeg commit `8dca1586f468bfcbb78ae3ed618af1361d9f140a`, on FFmpeg's `release/8.1` branch (n8.1.3-27-g8dca1586f4): https://github.com/FFmpeg/FFmpeg/tree/8dca1586f468bfcbb78ae3ed618af1361d9f140a

These libraries are linked into the two programs:

| Library | Version | License | Source |
|---|---|---|---|
| libass | 0.17.5 | ISC | https://github.com/libass/libass |
| FreeType | 2.14.3 | FreeType License (FTL) | https://freetype.org |
| FriBidi | 1.0.18 | LGPL-2.1-or-later | https://github.com/fribidi/fribidi |
| HarfBuzz | 15.2.0 | MIT (Old MIT and Modern Variant) | https://github.com/harfbuzz/harfbuzz |
| libunibreak | 8.0.1 | zlib | https://github.com/adah1972/libunibreak |
| dav1d | 1.5.5 | BSD-2-Clause | https://code.videolan.org/videolan/dav1d |

Portions of this software are copyright (c) 2026 The FreeType Project (https://freetype.org). All rights reserved.

Every license text is in `ffmpeg/LICENSES.txt`.

## whisper.cpp (MIT), bundled

`runtimes/whispercpp-b5454-macos-metal/whisper-cli` is whisper.cpp at tag `b5454`, commit `d1be6fde11ac6e0407606b4e42fe72d34add8037`, built from source for this app with Metal. Copyright (c) 2023-2026 The ggml authors. It compiles in ggml (MIT), miniaudio (public domain or MIT-0), stb_vorbis (public domain or MIT) and, inside ggml, YaRN rope scaling from https://github.com/jquesnelle/yarn (MIT, Copyright (c) 2023 Jeffrey Quesnelle and Bowen Peng). The license texts are in `runtimes/whispercpp-b5454-macos-metal/LICENSES.txt`.

## Source code and rebuilding (LGPL)

- `ffmpeg/BUILD.txt` records every source with its SHA-256 or commit, the options and the compiler.
- The recipe is `scripts/mac/build_media_tools.py` with the pins in `installer/mac-tools.json`, both in this project's repository. To use a changed version of FFmpeg, FriBidi or any other part, change its source and run that script on an Apple-silicon Mac.
- Each release that carries the Mac app also offers the exact source archives these programs were built from (`mac-corresponding-source`). On request to the project address above we will send them for three years after the version's release.
- You may replace `ffmpeg` and `ffprobe` with your own build: set `VST_FFMPEG_DIR` to the folder that holds yours. Changing a file inside the app breaks its signature, so sign the app again with `codesign --force --deep --sign -` after you do.

## Python backend (inside `backend/`)

Python 3.11 (PSF License), FastAPI and Starlette (MIT, BSD-3-Clause), Uvicorn (BSD-3-Clause), Pydantic (MIT), NumPy (BSD-3-Clause, with its bundled libraries), ONNX Runtime CPU (MIT), click (BSD-3-Clause), opentelemetry-api (Apache-2.0), opencc-purepy (MIT; its OpenCC dictionaries are Apache-2.0, see THIRD-PARTY-NOTICES.md), PyInstaller bootloader (GPL-2.0-or-later with the PyInstaller bootloader exception, which permits this use). No PyTorch and no CUDA files are in it. The license texts of click and opentelemetry-api are in their `.dist-info` folders in `backend/_internal/`.

The NumPy wheel the Apple silicon build installs (`macosx_14_0_arm64`) uses Apple's Accelerate and carries no OpenBLAS, libgfortran or libquadmath. The other Mac wheel of NumPy (`macosx_11_0_arm64`) does carry them, so a build that took it would need their source in `Yimu_<version>_macos-sources.zip` too.

The Python build it is packed from brings OpenSSL 3 (Apache-2.0; `libcrypto.3.dylib`, `libssl.3.dylib`) and ncurses 5 (MIT-style; `libncursesw.5.dylib`). Their license texts are in `licenses/LICENSES-backend-libraries.txt`. Other code compiled into Python's own modules is listed at https://docs.python.org/3.11/license.html.

## App shell and front end

Tauri 2 and its plugins (MIT or Apache-2.0), React (MIT), Lucide icons (ISC, Feather part MIT). The icon notices are in `THIRD-PARTY-NOTICES.md`. The app uses the web view that comes with macOS.

## Downloaded after install (not in the app)

Each row is in `backend/manager/registry.json` with its pinned address, size and SHA-256. The settings page lists the same.

| Item | Version | License | Source |
|---|---|---|---|
| Whisper large-v3-turbo (ggml) | whisper.cpp model repo commit `5359861c739e955e79d9a303bcbc70fb988958b1` | MIT | https://huggingface.co/ggerganov/whisper.cpp |
| Qwen3-ASR 1.7B, GGUF q8_0 (cstr) | commit `674df5d44b50a63e7102a18895ed20e3f91de301` | Apache-2.0 | https://huggingface.co/cstr/qwen3-asr-1.7b-GGUF |
| Qwen3-ForcedAligner 0.6B, GGUF q8_0 (cstr) | commit `1ec5110602ccab18c878ddebedab0891e290a95c` | Apache-2.0 | https://huggingface.co/cstr/qwen3-forced-aligner-0.6b-GGUF |
| Silero VAD (ggml and ONNX) | v6.2.0 and v6.2.3 | MIT | https://github.com/snakers4/silero-vad |
| Qwen3-8B, GGUF Q4_K_M | commit `7c41481f57cb95916b40956ab2f0b139b296d974` | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-8B-GGUF |
| llama.cpp runtime (Metal) | b12068 | MIT, Apache-2.0 with LLVM exception | https://github.com/ggml-org/llama.cpp |
| CrispASR runtime (Metal) | v0.8.49 | MIT, BSD-3-Clause, Apache-2.0, MIT-0 | https://github.com/CrispStrobe/CrispASR |
