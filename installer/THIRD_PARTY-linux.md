# Third-party components of the Linux app

Yimu is free software under the GNU Affero General Public License, version 3 or later (AGPL-3.0-or-later). The full text is in `LICENSE`, next to this file.

**Source code of this application:** https://github.com/ANONEKO777/speech-subtitle-ai

If you use a modified copy of this program over a network, AGPL section 13 requires you to offer its users the source of your modified version.

The app holds the app shell, the front end, the backend (a PyInstaller build of the Python code), FFmpeg and `whisper-cli`. The files named here are in the app's resource folder: `/usr/lib/Yimu` after a `.deb` install, and `usr/lib/Yimu` inside the AppImage. The app holds no model files. It downloads models and the other speech and language runtimes after install, from the sources listed below.

## FFmpeg (LGPL-3.0-or-later), bundled

The `ffmpeg` folder holds `ffmpeg` and `ffprobe`, and the `lib` folder beside it holds their shared libraries (`libavcodec.so.62`, `libavdevice.so.62`, `libavfilter.so.11`, `libavformat.so.62`, `libavutil.so.60`, `libswresample.so.6`, `libswscale.so.9`). The app starts the two programs as separate processes and does not link them.

- Copyright (c) the FFmpeg developers. Licensed under the GNU Lesser General Public License, version 3 or later. The text is in `ffmpeg/LICENSE-FFmpeg-LGPL-3.0.txt`.
- This is the LGPL build. Its configure line has `--enable-version3` and `--disable-libx264 --disable-libx265`, and has neither `--enable-gpl` nor `--enable-nonfree`. `scripts/linux/build_media_tools.py` refuses to build if that changes. Burned-in video uses its OpenH264 encoder (BSD-2-Clause, built into these libraries).
- Build: BtbN/FFmpeg-Builds, release `autobuild-2026-10-31-12-59`, file `ffmpeg-n8.1.3-27-g8dca1586f4-linux64-lgpl-shared-8.1.tar.xz`, SHA-256 `493e89a48da02b9a7d217b60f7f60c3c917c9bed73459d8a106e5e987da082ef`. It is the same FFmpeg commit as the Windows installer's, `8dca1586f468bfcbb78ae3ed618af1361d9f140a`, on FFmpeg's `release/8.1` branch. `installer/linux-tools.json` holds the pin; `ffmpeg/BUILD.txt` repeats it with the configure line.
- **Corresponding source.** `Yimu_<version>_linux-sources.zip`, on the release page next to the AppImage and the `.deb`, holds the exact source of this build and of the system libraries in the AppImage: FFmpeg at the commit `8dca1586f468bfcbb78ae3ed618af1361d9f140a`, BtbN/FFmpeg-Builds at commit `5031c6f1082414e53688d39e521849905071070d` (tag `autobuild-2026-10-31-12-59`) with the scripts and patches that built it, the source of every library it links at the commit those scripts fix, whisper.cpp at tag `b5454`, and in `ubuntu/` the Ubuntu 22.04 source packages (`.dsc` and the files it lists) of the libraries copied into the AppImage. Its `README.txt` says what each folder holds and `sources.json` lists every file with its SHA-256. The zip is offered with the AppImage from the same page, so there is no separate written offer. The FFmpeg source is also at https://github.com/FFmpeg/FFmpeg/tree/8dca1586f468bfcbb78ae3ed618af1361d9f140a, built with the scripts at https://github.com/BtbN/FFmpeg-Builds (tag `autobuild-2026-10-31-12-59`), and `installer/source-pins.json` holds the pins.
- The build links many external libraries (libass, FreeType, HarfBuzz, dav1d, libvpx, Opus, LAME, OpenH264 and others). Their license texts are in `ffmpeg/FFmpeg-external-libraries.txt`. The libraries only the Linux build links (libdrm, libpulse, libxcb, libX11, OpenSSL) are in `ffmpeg/FFmpeg-external-libraries-linux.txt`. `installer/fetch_ffmpeg_licenses.py` collects both from each project's upstream.
- You may replace these files with your own build of FFmpeg: set `VST_FFMPEG_DIR` to the folder that holds your `ffmpeg` and `ffprobe`.

## whisper.cpp (MIT), bundled

`runtimes/whispercpp-b5454-linux-vulkan/` and `runtimes/whispercpp-b5454-linux-cpu/` hold `whisper-cli` and its ggml libraries: whisper.cpp at tag `b5454`, commit `d1be6fde11ac6e0407606b4e42fe72d34add8037`, built from source for this app with the Vulkan backend and every CPU variant of ggml. The CPU folder is the same build without `libggml-vulkan.so`. Copyright (c) 2023-2026 The ggml authors. It compiles in ggml (MIT), miniaudio (public domain or MIT-0), stb_vorbis (public domain or MIT) and, inside ggml, YaRN rope scaling from https://github.com/jquesnelle/yarn (MIT, Copyright (c) 2023 Jeffrey Quesnelle and Bowen Peng). The MIT text is the `LICENSE` file in each folder, and `BUILD.txt` records how it was built.

The build used the headers and the shader compiler (glslc) of the LunarG Vulkan SDK 1.3.296.0, which are build tools; nothing of the SDK is in the app. `whisper-cli` loads the system's Vulkan loader (`libvulkan.so.1`) when it starts.

## Python backend (inside `backend/`)

Python 3.11 (PSF License), FastAPI and Starlette (MIT, BSD-3-Clause), Uvicorn (BSD-3-Clause), Pydantic (MIT), NumPy (BSD-3-Clause, with its bundled libraries), ONNX Runtime CPU (MIT), click (BSD-3-Clause), opentelemetry-api (Apache-2.0), opencc-purepy (MIT; its OpenCC dictionaries are Apache-2.0, see THIRD-PARTY-NOTICES.md), PyInstaller bootloader (GPL-2.0-or-later with the PyInstaller bootloader exception, which permits this use). No PyTorch and no CUDA files are in it. The license texts of click and opentelemetry-api are in their `.dist-info` folders in `backend/_internal/`.

NumPy's Linux wheel brings its own OpenBLAS (BSD-3-Clause) and two GCC runtime libraries, in `backend/_internal/` and in `backend/_internal/numpy.libs/`. They are shipped in both the AppImage and the `.deb`, and the AppImage has a third copy of each (and of OpenBLAS) in its `usr/lib/`, where its bundler puts the libraries it deploys:

- `libgfortran-*.so.5*` is libgfortran of GCC 8.3.1 (Red Hat `libgfortran5-8.3.1-2.1.1.el7`, GNU build id `5bbe74eb6855e0a2c043c0bec2f484bf3e9f14c0`). License: GPL-3.0-or-later with the GCC Runtime Library Exception 3.1.
- `libquadmath-*.so.0*` is libquadmath of GCC 4.8.5 (Red Hat `libquadmath-4.8.5-44.el7`, GNU build id `549b4c82347785459571c79239872ad31509dcf4`). License: LGPL-2.1-or-later. It has no runtime exception.

Their license texts are in `backend/_internal/numpy-2.4.6.dist-info/licenses/LICENSE.txt`. **Corresponding source.** The `gcc-runtime/` folder of `Yimu_<version>_linux-sources.zip` holds the Red Hat source packages they were built from: `gcc-libraries-8.3.1-2.1.1.el7.src.rpm` (libgfortran) and `gcc-4.8.5-44.el7.src.rpm` (libquadmath), each with the GCC source, Red Hat's patches and the spec file. `installer/source-pins.json` pins the SHA-256 and the GNU build id of each, and the release job that collects the zip stops when a library in the app has another build id. The same packages are at https://vault.centos.org/7.9.2009/os/Source/SPackages/. libquadmath is a shared library you may replace: put your own build of `libquadmath.so.0` in its place (in the AppImage, after `--appimage-extract`).

The Python build it is packed from brings OpenSSL 3 (Apache-2.0) and libffi (MIT); their license texts are in `licenses/LICENSES-backend-libraries.txt`. PyInstaller also copies into `backend/_internal/` the shared libraries of the build system (Ubuntu 22.04) that the Python modules load, such as zlib (Zlib) and liblzma (public domain). Other code compiled into Python's own modules is listed at https://docs.python.org/3.11/license.html.

## App shell and front end

Tauri 2 and its plugins (MIT or Apache-2.0), React (MIT), Lucide icons (ISC, Feather part MIT). The icon notices are in `THIRD-PARTY-NOTICES.md`.

The app draws its window with the system's WebKitGTK and GTK 3. The `.deb` uses the ones the system installs. The AppImage carries them and the libraries they need, copied from Ubuntu 22.04 ("jammy") when the AppImage was built: WebKitGTK, GTK 3, GLib, libsoup, GStreamer's base libraries and others, each under its own license, most of them LGPL-2.0-or-later or LGPL-2.1-or-later. They are in the AppImage's `usr/lib` folder under their file names. **Corresponding source.** Their source is the `ubuntu/` folder of `Yimu_<version>_linux-sources.zip`, on the release page next to the AppImage: the Ubuntu 22.04 source package of each library at the version copied into the AppImage, as the `.dsc` file and the files it lists with their SHA-256. The `.deb` carries none of them. It uses the ones your system installs, whose source your distribution provides (`apt-get source <package>`). You may replace those libraries: extract the AppImage with `--appimage-extract`, change `squashfs-root/usr/lib`, and run `squashfs-root/AppRun`.

## Downloaded after install (not in the app)

Each row is in `backend/manager/registry.json` with its pinned address, size and SHA-256. The settings page lists the same.

| Item | Version | License | Source |
|---|---|---|---|
| Whisper large-v3-turbo (ggml) | whisper.cpp model repo commit `5359861c739e955e79d9a303bcbc70fb988958b1` | MIT | https://huggingface.co/ggerganov/whisper.cpp |
| Qwen3-ASR 1.7B, GGUF q8_0 (cstr) | commit `674df5d44b50a63e7102a18895ed20e3f91de301` | Apache-2.0 | https://huggingface.co/cstr/qwen3-asr-1.7b-GGUF |
| Qwen3-ForcedAligner 0.6B, GGUF q8_0 (cstr) | commit `1ec5110602ccab18c878ddebedab0891e290a95c` | Apache-2.0 | https://huggingface.co/cstr/qwen3-forced-aligner-0.6b-GGUF |
| Silero VAD (ggml and ONNX) | v6.2.0 and v6.2.3 | MIT | https://github.com/snakers4/silero-vad |
| Qwen3-8B, GGUF Q4_K_M | commit `7c41481f57cb95916b40956ab2f0b139b296d974` | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-8B-GGUF |
| llama.cpp runtimes (Vulkan and CPU, Ubuntu builds) | b12068 | MIT, Apache-2.0 with LLVM exception | https://github.com/ggml-org/llama.cpp |
| CrispASR runtime (Vulkan) | v0.8.49 | MIT, BSD-3-Clause, Apache-2.0, MIT-0; its OpenBLAS (BSD-3-Clause), libgfortran (GPL-3.0-or-later with the GCC Runtime Library Exception), libgomp (GPL-3.0-or-later with the GCC Runtime Library Exception) and libquadmath (LGPL-2.1-or-later, no exception) | https://github.com/CrispStrobe/CrispASR |

The llama.cpp Ubuntu builds load the system's `libgomp.so.1` and `libssl.so.3`; the Vulkan builds load the system's `libvulkan.so.1`. The CrispASR archive carries its own `LICENSE` and `THIRD_PARTY_NOTICES.txt`.
