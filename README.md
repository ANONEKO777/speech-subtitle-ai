<div align="center">

**English** | [繁體中文](README.zh-TW.md) | [简体中文](README.zh-CN.md) | [日本語](README.ja.md)

# Yimu: video subtitle translator

**Turn a long English, Japanese or Chinese talk into well-timed bilingual subtitles and a key-points summary, on your own PC and your own GPU.**

![license](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue)
![platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-0078D6)
![runs](https://img.shields.io/badge/runs-locally%20on%20your%20GPU-f0b23e)
[![download](https://img.shields.io/badge/download-latest%20release-f0b23e)](https://github.com/ANONEKO777/speech-subtitle-ai/releases/latest)

<img src="docs/media/hero.png" alt="The player with English and Traditional Chinese subtitles under the video, and the cue list on the right" width="900">

</div>

Pick an English, Japanese, Mandarin Chinese, or mixed Japanese and English talk video that has no subtitles. The app recognizes the speech, cuts it into subtitle lines, translates them, writes a summary with chapters, and plays the video with the subtitles under it. Every step runs on your machine.

## Features

- **Two subtitle languages under the video.** Show the original, the translation, or both. By default the subtitles do not cover the picture and are not written into the video file.
- **Everything on your computer.** Import a video and the app recognizes the speech, splits it into lines, translates, and summarizes. If you stop it, it resumes where it stopped.
- **English, Japanese, Chinese, and mixed Japanese and English.** Choose the video language, or let the app guess it (not on a CPU-only setup).
- **Fix subtitles in place.** Edit the translation and timing in the list, ask the model to translate a line again, or recognize again a stretch that speech recognition missed, right from the row the subtitle list shows for it.
- **Term lists.** List how names, places, and products should be translated. The model uses the lists you turn on, and the app checks the result after it translates.
- **Summary with chapters.** A one-line overview, timed chapters, and key points. Click a time to jump there. AI writes the summary, so it can be wrong.
- **Library and playlists.** Continue where you stopped, and play talks in the order you choose.
- **Export.** SRT, ASS, VTT, and a Markdown summary. You can also burn the subtitles into an MP4, the whole video or a range you pick.
- **Batch queue.** Queue many videos and let them run, overnight if you like.
- **Setup wizard.** It recommends a profile for your hardware and downloads the models. The window speaks English, Traditional Chinese, Simplified Chinese, or Japanese.

| Original only | Translation only | Both |
| --- | --- | --- |
| <img src="docs/media/mode-en.png" alt="Original only mode (the original of this talk is English)" width="290"> | <img src="docs/media/mode-zh.png" alt="Chinese only mode" width="290"> | <img src="docs/media/mode-both.png" alt="Bilingual mode, original and translation" width="290"> |

| A summary with chapters | A real player with a library |
| --- | --- |
| <img src="docs/media/summary.png" alt="The summary tab with a chapter card and key points" width="440"> | <img src="docs/media/library.png" alt="The library tab with thumbnails, language chips and the play queue" width="440"> |

## Supported languages

The app recognizes the speech of four kinds of video, and translates each kind into its own set of subtitle languages. In the app, the settings page shows the same lists under "Supported languages", together with what this computer can run right now.

<!-- languages:begin. Written by `uv run python scripts/language_tables.py --write` from the app's language tables. Edit the script, not this block. -->

| Video language | Subtitle languages |
| --- | --- |
| English | **Supported**: Traditional Chinese (Taiwan), Simplified Chinese, Japanese, Spanish, French, German, Portuguese (Brazil), Italian, Russian, Vietnamese, Indonesian<br>**Experimental**: Korean, Thai |
| Japanese | **Supported**: Traditional Chinese (Taiwan), Simplified Chinese, English<br>**Experimental**: Korean, Spanish, French, German, Portuguese (Brazil), Italian, Russian, Vietnamese, Thai, Indonesian |
| Japanese and English mixed | **Supported**: Traditional Chinese (Taiwan)<br>**Experimental**: Simplified Chinese, English, Korean, Spanish, French, German, Portuguese (Brazil), Italian, Russian, Vietnamese, Thai, Indonesian |
| Chinese (Mandarin) | **Supported**: English<br>**Experimental**: Japanese, Korean, Spanish, French, German, Portuguese (Brazil), Italian, Russian, Vietnamese, Thai, Indonesian |

**Supported** pairs are regular choices. **Experimental** pairs work, but their translation quality has not been rated yet: a sentence may fail and be left blank or shown in English, and the window labels them “experimental”. A subtitle language that is not listed for a video language is not available for it.

<!-- languages:end -->

Chinese means Mandarin. Cantonese is not supported, and the language guess can call a Cantonese video Chinese. What each video language needs on your computer, the other limits and how the translations of Japanese, Chinese and mixed talks were checked are in the [guide](docs/GUIDE.md#supported-languages).

## Download and install

Every file is on the [latest release](https://github.com/ANONEKO777/speech-subtitle-ai/releases/latest) page.

| System | Download |
| --- | --- |
| 64-bit Windows | `Yimu_<version>_x64-setup.exe` |
| Mac with Apple silicon (M1 or later), macOS 14 or later | `Yimu_<version>_aarch64.dmg` |
| 64-bit x86 Linux with glibc 2.35 or later (Ubuntu 22.04 or Debian 12 and later) | `Yimu_<version>_amd64.deb` or `Yimu_<version>_amd64.AppImage` |

There is no version for an Intel Mac or for ARM Linux. On the first start, the setup wizard checks your PC, lists what it would download (the speech and language models and the programs that run them, about 12 GB for the default profile) and waits for you to start.

- **The Windows installer is not code-signed.** Windows may warn you when you run it.
- **The Mac app is not notarized by Apple.** macOS blocks its first start, and you allow it once.
- **The Linux app has been tried only on GitHub's runners.** Nobody on the project has a Linux PC.

The steps for each system, how to check a download against `SHA256SUMS.txt` and how updates work are in the [guide](docs/GUIDE.md#download-and-install).

## System requirements

This project is developed and measured on one machine: Windows 11, an NVIDIA RTX 4090 with 24 GB of VRAM, and 64 GB of RAM. Other setups are not tested.

- **Windows.** An NVIDIA GPU and a current NVIDIA driver. The default profile expects at least 16 GB of VRAM and about 12 GB of disk. The backend also has an 8 GB profile (from 7 GB of VRAM) and a CPU-only profile (it expects about 15 GB of RAM). Neither has been run on matching hardware yet.
- **Mac.** The profile follows your memory. Keep about 20 GB of disk free for the models and your projects.
- **Linux.** The GPU profiles need a graphics card with a Vulkan driver. They have not been tried on real hardware.

The details for each system are in the [guide](docs/GUIDE.md#system-requirements).

## Demo video

https://github.com/user-attachments/assets/e2ca30a6-9098-4748-a5a7-86c3687cb118

[Download the video](docs/media/demo.mp4). About a minute and a half: import, progress, playback, switching modes, the shortcut list, an edit, a summary chapter jump, a second language and export, then the batch queue, the settings page and the first-run wizard. The progress and the queue run are sped up.

## Privacy

Speech recognition, translation and the summary run on your machine by default. The video and its audio are never uploaded, and the local API listens on `127.0.0.1` only, behind a per-run token.

The app uses the network to download models and to check for new versions. The app sends the text of your video to a server only if you set up a cloud model, Ollama on another computer, or a server you name. On Windows, the WebView2 runtime connects to Microsoft on its own, and Windows may send Microsoft diagnostic events written by the bundled ONNX Runtime. The [guide](docs/GUIDE.md#privacy) lists what leaves your PC and when.

## More documentation

- The [user guide](docs/GUIDE.md) has the install steps, every feature in detail, the [known limits](docs/GUIDE.md#known-limits), what is [in development](docs/GUIDE.md#in-development), building from source and the command line.
- [docs/MACOS.md](docs/MACOS.md) says what is supported on a Mac and what has not been tried.
- [docs/LINUX.md](docs/LINUX.md) says what GitHub's Linux runners prove and what they do not.

## Media credits

The screenshots and the demo video were made with a clip of the NASA "State of NASA" address by NASA Administrator Bill Nelson, 9 March 2023 ([NASA Image and Video Library](https://images.nasa.gov/details/2023%20%E2%80%98State%20of%20NASA%E2%80%99%20Address%20from%20Administrator%20Bill%20Nelson)). The clip runs from 1:14 to 7:07 of the original. NASA media is generally not subject to copyright in the United States, [NASA's media usage guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/) apply, and NASA does not endorse this project. The clip itself is not in this repository. The subtitles and the summary in the images were produced by this app.

## License

[GNU Affero General Public License v3.0 or later](LICENSE) (AGPL-3.0-or-later). Third-party notices are in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
