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

- **Bilingual subtitles under the video.** The subtitles sit under the video, not on top of it, and they are separate from the video file. Switch between the original only, the translation only, or both.
- **The whole pipeline runs locally.** Import a video and the window shows the seven steps as they happen: audio extraction, voice detection, speech recognition, sentence splitting, translation, subtitle output and the summary. Stop it halfway and it resumes at the step it stopped on.
- **English, Japanese, Chinese and mixed videos.** The "video language" menu says what language the people in the video speak: English, Japanese, Japanese and English mixed, or Chinese. You can pick it yourself, and the app also guesses it once, but the guess can be wrong.
- **Fix a line right in the list.** Double-click a cue, or press F2 on it, to edit its time and text. To have the model translate a line again, open its editor and press "Translate again".
- **Term lists.** Names of characters, places, products and other terms come out right when you list them. Every translation made with lists on is checked when it finishes.
- **A summary with chapters.** The summary tab shows a one-line gist, chapters with timestamps, key points and takeaways. The language model on your PC writes the summary, and it can be wrong, so the app says so under every summary.
- **A real player with a library.** Every finished talk sits in a library with a thumbnail, its languages and a resume bar. Playlists keep talks together in the order you choose.
- **Export.** Export SRT (original, translation or bilingual), ASS, VTT, and the summary as Markdown. You can also burn the subtitles into an MP4, for the whole video, for 30 seconds from where you are, or for a part you choose.
- **Batch queue.** Queue many videos and let them run, overnight if you like, with a target language for each video.
- **Settings and first-run setup.** A setup wizard detects your GPU, VRAM, driver, RAM and free disk, recommends one of three profiles (24 GB GPU, 8 GB GPU, CPU only) and downloads what the profile needs. The window language is Traditional Chinese, English, Simplified Chinese or Japanese, or it follows the system.
- **Command line and local API.** Everything the window does is also available from the command line and a token-guarded local API.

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
| Japanese and English mixed | **Supported**: Traditional Chinese (Taiwan) |
| Chinese (Mandarin) | **Supported**: English<br>**Experimental**: Japanese |

**Supported** pairs are regular choices. **Experimental** pairs work, but their translation quality has not been rated yet: a sentence may fail and be left blank or shown in English, and the window labels them “experimental”. A subtitle language that is not listed for a video language is not available for it.

<!-- languages:end -->

Chinese means Mandarin. Cantonese is not supported, and the language guess can call a Cantonese video Chinese. What each video language needs on your computer, the other limits and how the translations were checked are in the [guide](docs/GUIDE.md#supported-languages).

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

The app connects to the network to download models and runtimes and to check for a new version. The text of your video goes to a cloud language model, to Ollama on another machine or to a server you name only if you set one up. On Windows, Microsoft's WebView2 runtime connects to Microsoft on its own, and ONNX Runtime writes start-up events that Windows may send to Microsoft. The [guide](docs/GUIDE.md#privacy) lists what leaves your PC and when.

## More documentation

- The [user guide](docs/GUIDE.md) has the install steps, every feature in detail, the [known limits](docs/GUIDE.md#known-limits), what is [in development](docs/GUIDE.md#in-development), building from source and the command line.
- [docs/MACOS.md](docs/MACOS.md) says what is supported on a Mac and what has not been tried.
- [docs/LINUX.md](docs/LINUX.md) says what GitHub's Linux runners prove and what they do not.

## Media credits

The screenshots and the demo video were made with a clip of the NASA "State of NASA" address by NASA Administrator Bill Nelson, 9 March 2023 ([NASA Image and Video Library](https://images.nasa.gov/details/2023%20%E2%80%98State%20of%20NASA%E2%80%99%20Address%20from%20Administrator%20Bill%20Nelson)). The clip runs from 1:14 to 7:07 of the original. NASA media is generally not subject to copyright in the United States, [NASA's media usage guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/) apply, and NASA does not endorse this project. The clip itself is not in this repository. The subtitles and the summary in the images were produced by this app.

## License

[GNU Affero General Public License v3.0 or later](LICENSE) (AGPL-3.0-or-later). Third-party notices are in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
