**English** | [繁體中文](GUIDE.zh-TW.md) | [简体中文](GUIDE.zh-CN.md) | [日本語](GUIDE.ja.md)

# Yimu user guide

This guide holds the details that the [README](../README.md) leaves out: installing step by step, every feature, the limits, building from source, the command line and privacy.

- [Download and install](#download-and-install)
- [Supported languages](#supported-languages)
- [Features](#features)
- [Known limits](#known-limits)
- [In development](#in-development)
- [System requirements](#system-requirements)
- [Run from source](#run-from-source)
- [Usage](#usage)
- [Privacy](#privacy)

## Download and install

Yimu (譯幕) runs on 64-bit Windows, on Macs with Apple silicon (M1 or later, macOS 14 or later), and on 64-bit x86 Linux with glibc 2.35 or later (Ubuntu 22.04 or Debian 12 and later). There is no version for an Intel Mac or for ARM Linux. The Linux version has been tried only on GitHub's runners (see [Linux](#linux)). Every file is on the [latest release](https://github.com/ANONEKO777/speech-subtitle-ai/releases/latest) page: `Yimu_<version>_x64-setup.exe` for Windows, `Yimu_<version>_aarch64.dmg` for a Mac, `Yimu_<version>_amd64.deb` and `Yimu_<version>_amd64.AppImage` for Linux, and `SHA256SUMS.txt`. Read [System requirements](#system-requirements) first: the default setup is made for a large GPU, and the smaller setups have not been tried on matching hardware.

### Windows

1. Download `Yimu_<version>_x64-setup.exe`.
2. Run it. It installs for your Windows account only and needs no administrator rights. The installer brings the app, its backend and FFmpeg, so you need no Python and no CUDA Toolkit.
3. Start the app. The setup wizard checks your PC, lists what it would download (the speech and language models and the programs that run them, about 12 GB for the default profile) and waits for you to start. If it says the Microsoft Visual C++ runtime is missing, follow its link first.

The installer is not code-signed yet, so Windows may warn you:

- **Microsoft Edge** may say the file "isn't commonly downloaded". Open the downloads list, select **...** on the file, select **Keep**, then **Show more** and **Keep anyway**.
- **SmartScreen** may show "Windows protected your PC". Select **More info**, then **Run anyway**.

### Mac

1. Download `Yimu_<version>_aarch64.dmg`, open it, and drag **Yimu** onto **Applications**.
2. Open Yimu from **Applications**. The app is signed ad hoc and not notarized by Apple, so macOS blocks the first start. On macOS 15 or later, select **Done**, open **System Settings**, then **Privacy & Security**, scroll to the line that names Yimu, select **Open Anyway**, enter your Mac password and select **Open**. On macOS 14, right-click (or Control-click) Yimu in Finder, choose **Open**, then select **Open** in the window that appears. You do this once. The steps follow Apple's documented behavior, and the wording of the buttons may differ on your Mac.
3. The setup wizard works as on Windows. It downloads the models and the runtimes that suit your Mac.

The Mac app carries its own FFmpeg and `whisper-cli`, so you install no other program. [docs/MACOS.md](MACOS.md) says what is supported and what has not been tried.

### Linux

1. On Ubuntu 22.04 or Debian 12 and later, download `Yimu_<version>_amd64.deb` and run `sudo apt install ./Yimu_<version>_amd64.deb`. On another distribution, download `Yimu_<version>_amd64.AppImage`, make it executable with `chmod +x`, and run it. The AppImage needs FUSE 2 (`libfuse2`, or `libfuse2t64` on Ubuntu 24.04).
2. Install the Vulkan driver of your graphics card: `mesa-vulkan-drivers` for AMD and Intel, the NVIDIA driver for NVIDIA. Without one the app runs on the CPU.
3. The setup wizard works as on Windows.

**Nobody on the project has a Linux PC.** The Linux app is built and tried only on GitHub's Ubuntu 22.04 runners, which have no GPU and no screen. It has not been run on a real Linux desktop or on a real graphics card. [docs/LINUX.md](LINUX.md) says what the runner proves and what it does not.

### Check the download

On Windows run `Get-FileHash <file name>` in PowerShell. On a Mac run `shasum -a 256 <file name>` in Terminal. On Linux run `sha256sum <file name>` in a terminal. Compare the result with the line for that file in the release's `SHA256SUMS.txt`.

The release also holds the exact source of the programs the app carries under licenses that ask for it, one zip for each system: `Yimu_<version>_windows-sources.zip`, `Yimu_<version>_macos-sources.zip` and `Yimu_<version>_linux-sources.zip`. Each has FFmpeg, the libraries built into it and whisper.cpp, and the Linux one also has the Ubuntu source packages of the system libraries inside the AppImage and the source of the two GCC runtime libraries (libgfortran and libquadmath) that numpy brings inside the backend. Its `README.txt` says what each folder holds, and `sources.json` lists every file with its SHA-256.

### Updating

On Windows, on a Mac and on Linux the app checks GitHub for the newest published release when it starts, at most once a day, and when you press "Check for updates" in the settings. It offers a new version in a banner and installs nothing until you click. The update is checked against its signature before it installs. On a Mac, an app that macOS runs from a read-only place (the disk image, or a download you have not moved) cannot update: the app says so and asks you to drag it into **Applications** and open it from there. macOS may also ask for an administrator's name and password. On Linux the AppImage replaces its own file, which must be writable by you, and the `.deb` installs with `pkexec`, which asks for your password. If you installed a 0.1.0 build by hand, download and run the new installer by hand once: the update signing key changed, so that build cannot update itself. If the installer asks you to uninstall the old version, leave the box that deletes downloaded data unticked, and your models and projects stay.

## Supported languages

The first table says what each video language needs on your computer, and the second the code of each subtitle language. The subtitle languages each video language can get are in the [README](../README.md#supported-languages).

<!-- languages:begin. Written by `uv run python scripts/language_tables.py --write` from the app's language tables. Edit the script, not this block. -->

| Video language | Code | Subtitles by default | Needs on your computer |
| --- | --- | --- | --- |
| English | `en` | Traditional Chinese (Taiwan) | Nothing extra |
| Japanese | `ja` | Traditional Chinese (Taiwan) | Nothing extra |
| Japanese and English mixed | `ja+en` | Traditional Chinese (Taiwan) | A GPU (no CPU mode) and the Qwen3-ASR speech engine files, which the 24 GB model set installs |
| Chinese (Mandarin) | `zh` | English | Nothing extra |

“Nothing extra” means the speech model your profile installs is enough.

| Code | Subtitle language |
| --- | --- |
| `zh-TW` | Traditional Chinese (Taiwan) |
| `zh-CN` | Simplified Chinese |
| `en` | English |
| `ja` | Japanese |
| `ko` | Korean |
| `es` | Spanish |
| `fr` | French |
| `de` | German |
| `pt` | Portuguese (Brazil) |
| `it` | Italian |
| `ru` | Russian |
| `vi` | Vietnamese |
| `th` | Thai |
| `id` | Indonesian |

<!-- languages:end -->

**Limits:**

- Other video languages, such as Korean or Spanish speech, are not recognized. Chinese means Mandarin. Cantonese is not supported, and the language guess can call a Cantonese video Chinese.
- A mixed Japanese and English video can be translated into every subtitle language except Japanese. Only Traditional Chinese (Taiwan) is supported; the others are experimental. It has not been tried on a Mac.
- No native reader has rated the experimental pairs, or the Chinese to English translation. English and Simplified Chinese from Japanese were compared by a language model only (see below).
- A burned-in subtitle needs a font on the computer that draws the language. When none is installed, the window names the font to install.
- When a video has several audio tracks, the app uses the first one.

### How the translations of Japanese talks were checked

English and Simplified Chinese are translated straight from the Japanese, not through Traditional Chinese. They were checked automatically and by a blind comparison on 12 sample lines each, judged by a language model. For English the project owner's pick is also recorded: of the 11 sentences where the routes differed, the owner chose the direct translation from Japanese for 10. Neither was a panel of native speakers. The ten experimental languages were checked automatically and by the same language-model pass on 8 sample lines each (12 for Korean), and no native speaker has judged their quality. A sentence that fails every check is shown in English (Korean) or left empty (every other experimental language), and the window marks it.

A Japanese sentence often needs more than two lines in the other nine languages (Spanish to Indonesian). Under the video, in exported subtitle files and in burned-in video such a sentence is shown as several screens of at most two lines of 42 characters, one after another within its own time. The cue list and the editor keep it whole. A line break you type in the editor is kept. When a sentence is too short in time for the screens it needs, its lines are shared among the screens its time allows, so a screen can have more than two. A word longer than a line takes a line of its own. Thai lines and screens are cut between words, with the dictionary that Windows and macOS ship. For a Japanese or Chinese talk, burned-in Russian and Vietnamese use Arial, and Thai uses Leelawadee UI or Tahoma.

Quality differs by language. For Japanese talks the evidence is 149 sample lines checked with a test script that is not the app itself (`docs/p25/ja-multilang-evidence.md`). For Korean, the automatic checks failed 6 of the 149 lines (4 percent): the model kept writing kana or Chinese characters inside the Korean and the line failed every attempt. In the blind pass by a language model, no Korean route was usable as is. That language model reads Thai, Vietnamese and Indonesian poorly, so its verdicts on those three have low confidence. For Thai, nobody who reads it has checked a sample. The automatic style and problem checks found a phrase the Japanese does not have in one line and garbled katakana names. All ten languages are marked experimental for that reason.

### How the translations of Chinese talks were checked

The ten experimental languages for a Chinese talk (Korean to Indonesian) were checked only by the app's automatic checks, on 185 sample lines from two real Mandarin videos, a 55 minute talk and a 10 minute explainer, as the app's speech engine recognized them (`docs/zh-multilang-evidence.md`). The test translated the lines with the app's own translation route. No native speaker has judged the quality of any of the ten. The author, a language model, read 3 lines of each language and found one Korean line whose meaning was reversed, which is a weak signal and no review. For Korean, 6 of the 185 lines (3 percent) failed every attempt, because the model kept writing Chinese characters inside the Korean: as for a Japanese talk, 5 of them show the English translation instead and 1 is left empty. Russian and Vietnamese failed 2 lines each, French and Indonesian 1, and Spanish, German, Portuguese, Italian and Thai none. Those lines are left empty, and the window marks them. The checks do not catch everything. The app takes most hesitation sounds such as "Euh" or "Äh" off the start of a line, but one inside a line stays. A few Thai lines end with a polite particle. Some Korean lines use a plain ending instead of the polite one. A Chinese sentence often needs more than two lines in these languages, so it is shown as screens of two lines, as described above for Japanese talks.

### How the translations of mixed Japanese and English talks were checked

The twelve experimental languages for a mixed talk were checked only by the app's automatic checks, on 204 sample lines (83 Japanese and 121 English) of one real 54 minute talk with a Japanese speaker and an English interpreter, as the app's speech engine recognized and tagged them (`docs/mixed-multilang-evidence.md`). Each line went through the route of its own language: a Japanese line with the route of a Japanese talk, an English line with the route of an English talk. No native speaker has judged the quality of any of the twelve. For Korean, 4 of the 83 Japanese lines (5 percent) failed every attempt, because the model kept writing kana or Chinese characters inside the Korean; they show the English translation instead, as for a Japanese talk. German, Russian, Vietnamese and Thai failed 1 Japanese line each, left empty. One English line that is a repeated sound word, not a sentence, keeps its English in the Latin-letter languages and Vietnamese. In English subtitles all 121 English lines stayed as the speaker said them. The checks do not catch everything: a Thai line can still hold a polite particle, a few Korean lines use a plain ending instead of the polite one, and nothing checks that a name comes back with its right Latin spelling. The interpreter repeats the speaker, so the subtitles say most points twice.

## Features

### The whole pipeline runs locally

Import a video and the window shows the seven steps as they happen: audio extraction, voice detection, speech recognition, sentence splitting, translation, subtitle output and the summary. Every step is cached in the project folder. Run it again and finished steps are skipped. Stop it halfway and it resumes at the step it stopped on. Change the translation model and only translation, export and the summary run again.

<img src="media/import-progress.png" alt="The import screen at 61 percent, in the translation step, with the seven-step strip" width="760">

### Bilingual subtitles under the video

The subtitles sit under the video, not on top of it, and they are separate from the video file. Switch between the original only, the translation only, or both. The video never changes size when you switch, and the cue list on the right follows playback. Click a cue to jump to it.

| Original only | Translation only | Both |
| --- | --- | --- |
| <img src="media/mode-en.png" alt="Original only mode (the original of this talk is English)" width="290"> | <img src="media/mode-zh.png" alt="Chinese only mode" width="290"> | <img src="media/mode-both.png" alt="Bilingual mode, original and translation" width="290"> |

### Fix a line right in the list

Double-click a cue, or press F2 on it, to edit its time and text. Enter saves, Esc cancels, and Ctrl+Z undoes. A bad edit is refused with the reason shown in the row: overlapping the next cue, ending before it starts, running longer than 7 seconds, empty text, or a malformed time. The English line is the recognition result and stays read-only, because the translations and the summary are built from it.

To have the model translate a line again, open its editor and press "Translate again". A line whose translation failed has the same button on its row, and the note above the list has "Translate failed lines again" for every failed line of the subtitle language shown. The model gets the same instructions, glossary and neighbouring lines as the first translation, and its answer must pass the same checks, so a line whose answers all fail them stays as it was and the window says so. A line that kept the original words after a failed translation counts as failed too, and has the same buttons. A draft you typed in the editor is saved as your edit first, so Ctrl+Z puts it back. If the model stops answering part-way, the lines it finished are kept and the window says how many were not done. If the window loses its connection to the background service meanwhile, it goes on showing the job and Cancel keeps working until the job has ended, and only then reads the saved lines back. If they cannot be read back, the window says the lines may have been saved and that you should open the video again. The new text counts as your own edit: Ctrl+Z undoes it, the pencil marks it, it is kept when the project is translated again, and exports use it. A bar above the list shows the progress and has a cancel button, and a cancelled request changes nothing. While another video is being processed the request waits, so only one model runs at a time.

An edited cue is never overwritten silently. If you translate the same project again from the command line or the API, your edits are laid back over the new translation, and the run reports how many were kept and how many no longer fit.

| A refused edit | A saved edit |
| --- | --- |
| <img src="media/edit-error.png" alt="An overlapping time refused, with the reason shown in the row" width="440"> | <img src="media/edit-saved.png" alt="A saved edit marked with a pencil" width="440"> |

### Term lists

Names of characters, places, products and other terms come out right when you list them. In Settings, under Term lists, you can make as many named lists as you like, for example one for a game series and one for your work. Each entry has the term as it is said in the video (add other spellings with `|`, such as the way speech recognition tends to write it), the translation you want in each subtitle language, and an optional note for the model. A list can be exported as a CSV or JSON file and imported again, so you can share it or edit it in a spreadsheet. A cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return gets a leading `'` in the CSV, and a cell that starts with `'` gets one more, so a spreadsheet shows it as text. Import removes it, so exporting and importing again gives the same list. A `|` or `\` inside a spelling is written `\|` or `\\`. Control characters are refused.

When you import a video, add videos to the batch queue, or open a video in the player, you choose which lists are on: none, one or several. The video remembers its lists, so adding a subtitle language, running recognition again from its dialog, and translating a line again use them too. In the window, "translating again" means those three. To apply the lists to a finished translation without translating it again, use "Correct with term lists" in the player. When two lists that are on translate a term differently, the picker says so before you translate and lets you choose which one to use. While translating, the model only gets the entries whose term occurs in the part it is translating, so a long list does not slow every request. A translation from a list is kept as written even where the app would otherwise change the wording, for example to Taiwan usage.

Every translation made with lists on is checked when it finishes. A stretch of a translated line that looks like a listed translation of a list that is on, and is itself no listed translation, is a look-alike. For example, with 帝帝帝大王 listed for King Dedede, 德德大王 is a look-alike. A spelling the translation kept as the original or speech recognition wrote it counts too: with 瓦豆魯迪 listed for Waddle Dee, a line that kept "Waldo D" has one. In Chinese, Japanese and Korean, "looks like" means a whole word in the same script that shares a run of at least two characters with the listed translation, is about as long, and lacks at most one character in four. A repeated syllable said for another counts as alike, so 德德 stands for 帝帝帝. A stretch cut out of a longer word is not a look-alike: 碰撞檢測 is not one of 碰撞體, and 材質編輯器 is not one of 材質球. Latin names are compared word by word with matching initials and capitalisation, so "Waldo D" stands for "Waddle Dee", but a plural or a longer form (Shaders, Meta Knights) is not a look-alike. Ordinary words (魔王, 國王, 大王 alone, 王子) are left. Listed translations shorter than 3 characters (Chinese, Japanese, Korean) or 4 letters (Latin) are not searched for. To keep a word that really is different (德德大王 is a real character), add it to a list. Where two lists that are on disagree, the translation you picked counts and the other one is treated as wrong.

A look-alike changes its line by itself only when all of these hold: the original of that line says the term (one of its spellings, or what speech recognition made of it), the translation has the listed translation fewer times than the original says the term, and the model, asked whether that stretch means that term in that line, says yes. The model is then told exactly which stretch to replace with which term. Its line is kept only if nothing away from the term changed. It may add or drop up to 3 characters right beside the term, for example an article. Otherwise the stretch is replaced directly. Every other look-alike in Chinese, Japanese or Korean is only a suggestion: its line stays as it is, and the review panel shows the line it would become with an Apply button. A Latin look-alike whose original does not say the term is not even suggested, because a word such as Unit or Kirkby is far more often a word of its own than a misspelling of Unity or Kirby. The review panel marks a suggestion "Suggestion, not applied yet". A reviewed line is not kept when it puts in a name or word the line did not have (an article or particle is fine, Japanese の, が and は included), and a Latin listed translation is counted as a whole word in any capitalisation, so a correct "lightmap" is never rewritten as "Lightmap", and "unity" inside "community" does not count as "Unity".

The check also lets the model judge, by itself, the lines with no look-alike whose original says a listed term, or a misspelling speech recognition made of it (king dedeat for King Dedede), more often than the translation has the listed translation. Such a change is kept only if it puts the listed translation in place of a word or two (not added on to the line, and not in place of a whole clause), writes it no more often than the original says the term, and changes nothing away from it.  Ordinary words that only begin like a name (with Dee, behind the) are not taken for a misspelling of it, but a cut or misspelt name is still found in any case (Waldo D, waldo d, King Didit).

The check runs by itself after every translation with lists on: an import, an item of the batch queue, adding a language, the dialog that runs recognition again, and translating a line again (only on the lines that changed). Lines you edited by hand are not touched by this run. The changes are saved as your own edits and listed in the review panel with the suggestions. There you can undo or redo each change, undo all of them, apply a suggestion with one click (Undo makes it a suggestion again), and press Done to close the panel. The panel comes back after a restart until you close it. A review made by itself says so, and tells you to add the word to a list to keep it.

"Correct with term lists" in the player runs the same check on a finished translation, with a progress bar and a Cancel button, including lines you edited by hand. The fixes are saved as your own edits, so they are marked, they survive a restart and a new translation, and exports use them. The model can still miss a wrong term or leave one it was not sure of.

### A summary with chapters

The summary tab shows a one-line gist, chapters with timestamps, key points and takeaways. Click a chapter's timestamp and the video jumps there. The language model on your PC writes the summary, and it can be wrong, so the app says under every summary that it is AI-generated and may contain errors, and tells you to go by the original video.

<img src="media/summary.png" alt="The summary tab with a chapter card and key points" width="760">

### A real player with a library

Every finished talk sits in a library with a thumbnail, its languages and a resume bar. The play queue steps from one talk to the next, and a talk reopens where you stopped. The controls sit over the bottom of the picture, so the subtitles stay below it. You get play, previous and next talk, previous and next line, volume, a seek bar, speed from 0.5 to 2, an A-B loop, a subtitle offset, a screenshot of the current frame, picture in picture and fullscreen. Frame step and the other keys are on the keyboard, and `?` lists them all. Drop a video on the window to import it. To take a talk out of the library, press the bin button on its card. A question lists what is deleted, such as the subtitles, your edits, the summary and the kept previous version. That cannot be undone. It removes only what this app keeps for the video: your video file and the files you exported stay.

Playlists keep talks together in the order you choose. Make one with "New playlist" at the top of the library tab, and put a talk in it with the list button on its card. A talk can be in several playlists. Open a playlist to see only its talks: drag a row, or press the arrow keys on its handle, to change the order, and remove a talk from the list there. "Continue" opens the talk you last opened from the playlist, where you stopped, and goes on to the next talk if you had watched it to the end. A talk opened from a playlist plays the next talk of the playlist when it ends. Deleting a playlist keeps its talks in the library. Deleting a talk from the library takes it out of every playlist, and a talk whose video file has gone shows as missing. The playlists are kept in `playlists.json` in the data folder.

The offset does not rewrite the cues. It is applied when you play and when you export, so you can take it back.

Speech recognition changes between versions of the app. A talk whose subtitles came from an earlier version shows an "Earlier recognition" chip and a notice with a button to run recognition again, and the same action is on every library card and in the player. It recognizes the speech with the current version, then translates and writes the summary again, which can take as long as the first time. The new subtitles can differ from the old ones and are not necessarily better, and your hand edits are replaced. The current subtitles stay until the new ones are complete. They are then kept as one backup that you can put back, and putting it back swaps the two. Only one backup is kept, so the backup the video already had is deleted when the new subtitles replace the current ones. The window says all of this in a question before it starts.

Recognition can miss a stretch of a talk completely, so the subtitles have a hole of a minute or more. The subtitle list shows each stretch of 20 seconds or more without subtitles as a dashed row, such as "No subtitles from 0:59 to 2:31, 1 min 32 s", with a "Recognize this part again" button that opens a window on exactly that stretch. "Subtitles missing or wrong? Recognize a part again" under the list opens the same window where the player is. The window fixes only the part you choose. Pick the part on the timeline, or pick one of the holes the window lists. The part grows to whole subtitle lines, so no line is cut in two. The app sends the part to the same speech engine and video language as before, in fixed pieces and without voice detection, because voice detection is most often what skipped it. A talk in Japanese and English is first cut at its pauses, as on its first recognition, so that each piece holds one language, and every stretch those pieces leave out still goes to the engine in short pieces. It makes new lines from what it hears and translates them into every finished language. Everything outside the part stays as it is, your edits included. Edits inside the part are replaced, and the window says how many before it starts. If nothing is heard in the part, the engine fails or you stop it, the subtitles stay as they were. The summary is not changed. When the part is done, the window offers "Make the summary again", which writes it from the new lines. "Undo" puts back the subtitles from before the last part you recognized again. Only that one step can be undone, and only until the subtitles change again, for example when you edit a line or add a language.

<img src="media/library.png" alt="The library tab with thumbnails, language chips and the play queue" width="760">

<img src="media/shortcuts.png" alt="The keyboard shortcut list opened over the player" width="760">

### Export

Export SRT (original, translation or bilingual), ASS, VTT, and the summary as Markdown. Subtitle files are plain UTF-8 and open in any player. You can also burn the subtitles into an MP4, for the whole video, for 30 seconds from where you are, or for a part you choose. "Burn subtitles into MP4 (choose a part)" opens a timeline like a video editor's: it starts on 30 seconds from where you are, shows the subtitle lines as blocks, and you drag the yellow start and end edges, move the whole part, or drag across an empty spot to draw a new one. The edges snap to the start and end of lines and to the playhead (hold Alt to place them freely). Ctrl + wheel or a pinch zooms, from the whole video down to single frames, and the wheel scrolls. You can also type the start, end or length, mark the start and end at the playhead with I and O, and play the part in the preview with the subtitles as they will be burned in. "Export this part" writes `<video>.<start>_<end>.<language>.burned.mp4` with the same progress and Cancel as the other exports. Closing the picker does not stop the export: its progress stays on the player.

<img src="media/export-menu.png" alt="The export menu listing SRT, ASS, VTT, the summary and the burned-in video" width="760">

### Batch queue

Queue many videos and let them run, overnight if you like. Add several files at once, pick a folder, or drop files on the window, and choose a target language for each video. The panel shows each video's state, its current step and an estimate of the time left. Pause the queue or one video, cancel, retry, remove, or drag a row to reorder. A finished row opens in the player. "Clear finished" removes the finished rows, except one whose video could not yet be added to its playlist: it stays, the window says so once, and the app tries again at the next clear and at the next start. When the queue ends you get a notice in the window and a system notification. The app can also put the PC to sleep or shut it down, but that is off by default and needs your confirmation first. The add dialog can also put the videos in a playlist, one you have or a new one, and each joins it once it has its subtitles, in the order you added them.

| Adding videos, one language each | A queue at work |
| --- | --- |
| <img src="media/queue-add.png" alt="The add dialog with five clips and a language for each" width="440"> | <img src="media/queue-running.png" alt="The queue with one video done, one nearly done and three waiting" width="440"> |

### Settings and first-run setup

When you start the app and a model or a program that your profile needs is not installed, a setup wizard detects your GPU, VRAM, driver, RAM and free disk. It recommends one of three profiles (24 GB GPU, 8 GB GPU, CPU only), lists every download with its size and license, downloads with progress and a cancel button, and ends with a self-test. If the GPU test fails, it falls back to the CPU and says why.

The gear button opens the settings page. There you can verify, repair, re-download or delete each model and runtime, check for updates, move the models folder, switch the profile at any time, choose the language model (built in, Ollama, or a cloud model after you agree that the text leaves your PC), and read the license of every component. On Windows, on a Mac and on Linux the app also checks for a new version at startup, at most once a day, and offers it in a banner. It installs nothing until you click, and you can turn the check off on the same page. The "Supported languages" page lists the video languages the app recognizes and the subtitle languages each can be translated into, marks the experimental ones, and greys out a video language this computer cannot process now, with the reason.

Two more settings pages are about looks. The window language is Traditional Chinese, English, Simplified Chinese or Japanese, or it follows the system, and a change applies at once with no restart. The Simplified Chinese and Japanese window texts are machine translations that no native speaker has reviewed, and the picker says so. The app icon page lets you pick the color of the app icon from a set of color pairs. It changes at once and stays after a restart or an update. On Windows it applies to the window, the taskbar button and the Start menu and desktop shortcuts the installer made, but not to an icon you pinned to the taskbar or to the program file. On a Mac the Dock shows the color while the app is open. On Linux the page is not shown.

| First-run wizard | Downloading, with progress |
| --- | --- |
| <img src="media/wizard.png" alt="The first-run wizard with the detected RTX 4090 and three profiles" width="440"> | <img src="media/wizard-downloading.png" alt="The wizard downloading models, with overall and per-file progress" width="440"> |

| Models and runtimes | Hardware and profile |
| --- | --- |
| <img src="media/settings-models.png" alt="The settings page listing installed models and runtimes" width="440"> | <img src="media/settings-hardware.png" alt="The hardware page with the detected GPU and the three profiles" width="440"> |

### Fourteen subtitle languages

Traditional Chinese (Taiwan) is the default for English and Japanese videos, and English for Chinese videos. A project can hold several languages side by side, and a selector in the cue column switches between them. Each language has its own prompt and its own script check, so a reply in the wrong writing system is rejected and asked again. See [Supported languages](#supported-languages).

<img src="media/languages.png" alt="The same talk shown in Japanese, with the language selector in the cue column" width="760">

### English, Japanese, Chinese and mixed videos

The "video language" menu says what language the people in the video speak: English, Japanese, Japanese and English mixed, or Chinese. It rests on "Auto". A Japanese video is recognized as Japanese, cut into subtitle lines at Japanese punctuation and meaning units, and translated into the language you pick beside it: Traditional Chinese (Taiwan) by default, or English, Simplified Chinese, or one of ten experimental languages (see [Supported languages](../README.md#supported-languages)). The subtitle language menu sits next to the video language menu. A Japanese project can hold several subtitle languages: a button in the cue column adds another one, which only translates again, and the language selector there switches between them, for playing, export and burned-in subtitles. In the batch queue one video can have several subtitle languages, each its own row with its own state, and a failed one can be retried alone. A sentence that failed every check is marked in the cue list with a count and the reason, and can be filtered. The bilingual mode of the player shows the Japanese original and the Traditional Chinese together under the video. The subtitle offset, editing, export and burned-in subtitles work the same as for English. Each item in the batch queue can have its own video language, and the library and the queue put a small tag on a Japanese video. The original is the source of the translation and the summary, so the list does not let you edit it, only the translation and the times. Burning Japanese subtitles needs a Japanese font on the computer: Yu Gothic, Meiryo or MS Gothic on Windows, and on a Mac one that macOS ships, such as Hiragino Sans. The window says so when there is none.

The third choice, "Japanese and English mixed", is for a talk where a Japanese speaker is followed by an English speaker. The app recognizes both languages in the one video, and every subtitle line keeps its own language. The cue list and the editor put a small "JA" or "EN" next to each original line, and only in a mixed video. In the bilingual mode of the player, each original line is shown in its own language, together with the translation line. The translation line is on top by default, and the toolbar switch "Traditional Chinese on top" (named after the subtitle language) swaps the order. Editing never merges two neighbouring lines of different languages. The library and the queue put the tag "Japanese + English" on these videos. The original subtitle file of a mixed video is exported as `<video>.ja-en.srt`, and burning subtitles into it needs the same Japanese font as a Japanese video. A mixed video is translated into Traditional Chinese (Taiwan) by default, or into Simplified Chinese, English, Korean, Spanish, French, German, Portuguese (Brazil), Italian, Russian, Vietnamese, Thai or Indonesian, which are all experimental. Each line is translated from its own language: a Japanese line as in a Japanese video, an English line as in an English video. In English subtitles the English lines stay as the speaker said them, and only the Japanese lines are translated. Japanese is not offered: its Japanese lines would be the speech recognition's text with no clean-up, and the rest would mostly repeat them. Picking the mixed choice shows a note that Traditional Chinese is the default, that the other subtitle languages are experimental, and that it needs the Qwen3 model files, which the 24 GB model set installs. The choice needs those Qwen3 speech engine files and a GPU, because it has no CPU mode. It has not been tried on a Mac. When this PC cannot run it, the choice is greyed out and its text says why, for example that the models are not installed or that this PC runs on the CPU. If a job starts anyway, the window shows the refusal message as it is. The app does not fall back to another engine.

The last choice, "Chinese", is for a talk in Mandarin. The app recognizes it as Mandarin and translates it into English, which is preselected and supported, or into Japanese, Korean, Spanish, French, German, Portuguese (Brazil), Italian, Russian, Vietnamese, Thai or Indonesian, which are all experimental. The Chinese original is the source of the translation and the summary. It is converted to Traditional characters unless you switch on "Keep the characters as recognized". The conversion changes only the character forms, never the wording. Exports of the original are named `<video>.zh.srt`, and the library and the queue put the tag "Chinese video" on these videos. Cantonese is not supported, and the language guess can call a Cantonese video Chinese. No native reader has rated the Chinese to English and Chinese to Japanese translations yet.

<!-- PLACEHOLDER(P24a): add a Japanese example screenshot here. It needs Japanese material that may be shown publicly, and none is available yet. -->

<!-- PLACEHOLDER(P24b): add a mixed Japanese and English example screenshot here. The talks used in testing are private, and no public material exists yet. -->

**Automatic language guess.** After you pick a video (paste a path, press "Choose file", or add a file in the Add dialog), the app takes 24 pieces of audio of 5 seconds each, spread evenly over the video, in the background and asks Whisper which language each piece is in. This takes about 3 to 5 seconds on an RTX 4090 and does not depend on the length of the video. The first guess on a computer, when neither the model nor the video has been read before, takes longer (about 11 seconds). When nearly every piece is in one language, the "video language" menu shows it and a line under the toolbar says so, for example "Detected: Japanese (100% confidence)". When the smaller language holds at least 15% of the pieces, the menu shows the mixed choice. A language you picked yourself is never replaced. When your choice differs from a clear guess, a short hint appears with a button that switches in one click. This is a guess and it can be wrong. For example, a long stretch of English in a Japanese talk can make the app call the talk mixed, and a very short video has too few pieces to say anything. A video with only music or noise gets no guess either, because a piece counts only when a voice detector finds speech in it. Songs with vocals are untested and may be named as a language. English, Japanese and Chinese are recognized. A PC that runs on the CPU makes no guess (each piece takes about 10 seconds).

**No import takes a language nobody picked or heard.** For a video that has no subtitles yet, from the toolbar on any screen or by dropping it on the window, the app waits for the guess when you did not pick a language (you can cancel, or stop waiting and choose). A clear guess starts the run, and the progress screen names it. When the guess is unsure, fails, takes longer than 25 seconds or cannot run here, or when a mixed talk is heard on a PC that cannot process it, the app asks you for the language. When you did pick one and the video clearly sounds like another, it asks once. A pick holds for one new video. A video that already has subtitles opens at once. The Add dialog follows the same rules for each file, and asks you to choose the language of a folder, whose videos are not checked.

**Limits:** Which subtitle languages each video language can get, and which of them are experimental, is in [Supported languages](../README.md#supported-languages). What each video language needs on your computer is in [Supported languages](#supported-languages) of this guide. You can pick the video language yourself. The app also guesses it once (see above), but the guess can be wrong, and it cannot choose between audio tracks.

### More

- Translation sends a fixed seed with every request.
- Closing the window stops the backend and every speech or language process under it.
- Everything the window does is also available from the command line and a token-guarded local API.

## Known limits

These are the limits of the current version, so you can decide what to trust.

- **The Windows installer is not code-signed.** Windows warns you when you run it (see [Download and install](#windows)). It has not been installed on a clean Windows PC yet. Its contents and an unpacked copy are checked automatically, and the checklist for a real install is in [installer/MANUAL_TEST.md](../installer/MANUAL_TEST.md).
- **The Mac app is not notarized by Apple.** macOS blocks its first start (see [Download and install](#mac)). It is built and tried on GitHub's macOS runners. The project owner has also run it on one Mac (install, first start, translation, language detection, delete, icon color, re-recognize and a Chinese talk). On 2026-12-10 the owner also updated that Mac from a 0.1.0 trial build (made after the update key changed) to 0.2.0 with the in-app update, and it worked. No other Mac or macOS version has been tried. The project owner has also updated on Windows with the in-app update, and it worked. No speed or memory figure exists for a Mac.
- **The Linux app has been tried only on GitHub's runners.** Nobody on the project has a Linux PC. It is built on Ubuntu 22.04 runners and tried there without a GPU (Vulkan runs on the CPU there), without a screen and without a person: its window opens, its backend answers and its speech engine runs. Nothing has been tried on a real graphics card, on Wayland or on another distribution, and nobody has played a video in its window. The AppImage update has been tried only on a stand-in file, and the `.deb` update not at all. No speed or memory figure exists for Linux. Video playback in the window needs the system's GStreamer plugins (`gstreamer1.0-plugins-good` and `gstreamer1.0-libav` on Ubuntu).
- **The features new in 0.3.0 and later** (translating a line again, playlists, term lists, recognizing a part again, burning in a part, and the new subtitle languages of Chinese and mixed videos) have been used in a real window on Windows only, not on a Mac or on Linux.
- **This project is developed and measured on one PC** (see [System requirements](#system-requirements)). The 8 GB GPU, CPU-only and 16 GB Mac setups have not been run on matching hardware.
- **A summary can be wrong.** A language model on your PC writes it, and the app says so under every summary.
- **Experimental target languages** have been checked by automatic tests and one language-model pass, and no native speaker has judged their quality (see [Supported languages](../README.md#supported-languages)). The Chinese to English and Chinese to Japanese translations have not been rated by a native reader either.
- **The Simplified Chinese and Japanese window texts** are machine translations that no native speaker has reviewed.

## In development

These are not in the app yet.

- **Choosing an audio track.** When a video has several audio tracks, the app uses the first one and you cannot choose.
- **Other source languages.** Only English, Japanese, Mandarin Chinese and the mix of Japanese and English are supported. Cantonese is not.
- **Deleting a saved cloud key.** The window can save a key and replace it, but not remove it.
- **A cloud key on a Mac or on Linux.** The app has no key store on a Mac or on Linux yet, so the settings page refuses to save a key there. Use the built-in model or Ollama.
- **Playing `.mkv`, `.avi` and similar files in the window on a Mac.** Not worked on.

## System requirements

This project is developed and measured on one machine: Windows 11, an NVIDIA RTX 4090 with 24 GB of VRAM, and 64 GB of RAM. Other setups are not tested.

### Windows

- Windows 64-bit. Windows 11 is the tested system.
- An NVIDIA GPU and a current NVIDIA driver. You do not need to install the CUDA Toolkit.
- The default profile expects at least 16 GB of VRAM. The backend also has an 8 GB profile (from 7 GB of VRAM) and a CPU-only profile (it expects about 15 GB of RAM). Neither has been run on matching hardware yet.
- Disk for the runtimes and models: about 12 GB for the default profile, which also fetches a fallback speech engine, and about 8 GB for the 8 GB profile. Add room for project folders.
- FFmpeg comes with the installer. When you run from source, you need ffmpeg on `PATH`, or its folder in `VST_FFMPEG_DIR`.

### Mac

- A Mac with Apple silicon (M1 or later) and macOS 14 or later. An Intel Mac is not supported: the app says so at start.
- The profile follows your memory. A Mac with 32 GB or more runs the speech model and the translation model one after the other. A Mac with 16 GB uses a smaller setting. A Mac with less than 16 GB is set to the CPU and is advised to use a cloud model. Those limits are design choices for a first run, not measurements.
- Keep about 20 GB of disk free for the models and your projects. That is a rough allowance, not a measured figure.
- The app carries FFmpeg and `whisper-cli`, so you install no other program.

### Linux

- 64-bit x86 Linux with glibc 2.35 or later: Ubuntu 22.04 or later, Debian 12 or later, or another distribution of that age. ARM Linux is not supported: the app says so at start.
- A graphics card with a Vulkan driver for the GPU profiles. The profiles are the Windows ones: the default expects 16 GB of video memory and the 8 GB profile 7 GB. The app reads the video memory of NVIDIA and AMD cards. An Intel GPU starts on the CPU profile, and you can choose another one on the profile page. None of these has been tried on real hardware.
- `fonts-noto-cjk` (or another Noto CJK font) for burned-in Chinese, Japanese and Korean subtitles.
- The app carries FFmpeg and `whisper-cli`, so you install no other program.

## Run from source

These steps are for developers and build the Windows app. To use the app, see [Download and install](#download-and-install). To build or run it on a Mac, see [docs/MACOS.md](MACOS.md). To build the Linux app, see [docs/LINUX.md](LINUX.md).

You need Python 3.11 or newer with [uv](https://docs.astral.sh/uv/), Node.js with npm, Rust with the MSVC toolchain (the Tauri 2 prerequisites), and ffmpeg.

```powershell
git clone https://github.com/ANONEKO777/speech-subtitle-ai.git
cd speech-subtitle-ai

uv sync                                   # backend environment, .venv
npm --prefix app ci                       # frontend dependencies
cd app; npx tauri build --no-bundle; cd ..   # builds app/src-tauri/target/release/video-subtitle-translator.exe
```

The speech and language models and their runtimes are not part of the repository. Start `app/src-tauri/target/release/video-subtitle-translator.exe`. While a model or a program that your profile needs is not installed, the setup wizard offers to download what your hardware needs from the public hosts. That takes a network connection and, for the default profile, about 12 GB of disk. You can skip it. The home screen then lists what is missing and fetches it with one button, and so does the hardware page in the settings.

Files land in `%LOCALAPPDATA%\video-subtitle-translator` (set `VST_USER_DATA` to use another folder). The window starts the Python backend from `.venv` and stops it when you close the window.

## Usage

### In the window

1. Paste the full path of a video or press "Choose file", then press "Import". Leave the "video language" menu on "Auto" to have the language detected, or pick it yourself. When the app cannot tell, it asks you. The progress screen names the video language and shows the current step. To process many videos, press "Add", or drop several files on the window, and give each its own language.
2. When it finishes you land in the player. A talk you processed before opens straight in the player, where you left off, and the library tab lists the others.
3. Use the mode switch for the original only, the translation only or both. The size, color and line spacing of the subtitles are in the toolbar.
4. Double-click a subtitle to edit it. Open the summary tab and click a chapter time to jump, and save files from the export menu. Press `?` for every keyboard shortcut.
5. The gear button opens the settings page, for models, the hardware profile and the language model.

The window plays what the system's web view can decode (WebView2 on Windows, WebKit on a Mac). H.264 with AAC in MP4 is the safe choice. If a video does not play, or only its sound plays, the window says so and asks for an H.264/AAC MP4 copy.

### From the command line

```powershell
uv run python -m backend.cli talk.mp4 --lang ja
```

This writes `talk.vst\` next to the video with `en.srt`, `ja.srt`, `bilingual.en-ja.ass`, `summary.ja.md` and `project.json`. Running the command again does nothing because every step is cached. `--lang` takes any code from [Supported languages](#supported-languages), and `--help` lists every option. A project keeps one translation per language.

For a Japanese video use `--source-lang ja`. It translates into Traditional Chinese by default, and `--lang` picks any other language of [Supported languages](#supported-languages) except Japanese, for example `--lang en` or `--lang fr`:

```powershell
uv run python -m backend.cli talk.mp4 --source-lang ja
```

In the project folder the Japanese original is `ja.srt` and the translation is `zh-TW.srt`.

For a talk that mixes Japanese and English use `--source-lang ja+en`. It translates into Traditional Chinese by default, and `--lang` picks any other language except Japanese, for example `--lang en` or `--lang ko`. Every language but Traditional Chinese is experimental. It needs a GPU and the Qwen3 model files, which the 24 GB profile installs:

```powershell
uv run python -m backend.cli talk.mp4 --source-lang ja+en
```

In the project folder the original-language subtitles are `src.srt` and the translation is `zh-TW.srt` (or `ko.srt` and so on for another language).

For a talk in Mandarin use `--source-lang zh`. It translates into English by default, and `--lang ja` gives Japanese. The ten other languages (`ko`, `es`, `fr`, `de`, `pt`, `it`, `ru`, `vi`, `th`, `id`) work the same way. All of them are experimental. `--keep-script` keeps the Chinese characters as recognized instead of converting them to Traditional characters:

```powershell
uv run python -m backend.cli talk.mp4 --source-lang zh
```

In the project folder the Chinese original is `zh.srt` and the translation is `en.srt`.

## Privacy

Speech recognition, translation and the summary run on your machine by default. The video and its audio are never uploaded, and the local API listens on `127.0.0.1` only, behind a per-run token.

This is what leaves your PC, and when:

- **To a cloud language model, if you choose one.** It is off by default, and the backend refuses to save the setting until you explicitly agree. From then on, translating and summarizing send the service you entered the text of your video (the transcript, the translations and notes made from it, and the entries of the term lists you turned on) together with your API key. On Windows the key is encrypted with DPAPI, can be written but not read back through the API, and does not appear in config files or logs. On a Mac and on Linux the app has no key store yet, so it refuses to save a key there.
- **To Ollama on another machine, if you point the app at one.** With the Ollama choice, that text goes to the address in "Ollama URL". The default, `http://127.0.0.1:11434`, is your own PC. If you enter the address of another machine, that machine receives the text of your video, and an `http://` address carries it unencrypted.
- **To a server you name yourself.** From the command line or the local API, `--llm` (in the API, `llm`) with a server address sends the text there without asking first. The command line also sends your API key there, without asking, if the environment variable `VST_LLM_API_KEY` holds one (`--llm-key-env` names a different variable); rather than send a key to another machine over plain `http://`, it stops with an error. A job that names an address through the local API sends no key.
- **When you press "Test connection".** The app asks the Ollama or cloud address for its list of models. No video text is sent. The cloud test sends your API key.
- **When you download models and runtimes**, in the setup wizard or on the settings page. The files come from `huggingface.co` and `github.com`, which may redirect to their own download servers. Those servers see your IP address, the time, the file you ask for and the user agent `video-subtitle-translator/0`. If `mirrors` is set in `storage.json` (the local API can set it too), those downloads go to the host named there instead, and a mirror may be an `http://` address, which carries the request unencrypted.
- **When the app checks for a new version.** It checks at startup, at most once a day, unless you turn off "Check for updates at startup" on the settings page (section "Check for updates"). The check asks GitHub for the `latest.json` file of this project's latest release. GitHub answers with a redirect to its own download server, so the app sends one more request there. Neither request sends a video, file name, setting or app version. GitHub sees your IP address, the time, and the name and version of the updater library (`tauri-plugin-updater`) as the user agent. A new version is only offered: it is downloaded from GitHub only when you click to install it. Pressing "Check for updates" in that section sends the same requests. The "Check for updates" button on the models page compares with the list that ships with the app and connects nowhere, unless you have put a `registry_url` into `settings.json`, which it then fetches.
- **When you run the Windows installer** on a PC that lacks Microsoft's WebView2 runtime, the installer downloads it from Microsoft.

**ONNX Runtime telemetry.** Voice detection uses Microsoft's ONNX Runtime, whose official builds have telemetry on by default. When the app loads it, it turns off what ONNX Runtime lets an application turn off. On Windows, a few start-up events are still written to Windows event tracing before that is possible. When we measured version 1.31.1, they held the processor name and number of logical processors, the amount of memory, the graphics card names and driver versions, the runtime's version and processor backend, and a few technical flags, and nothing from the video. Windows may collect these events and, depending on your Windows diagnostic data settings, send them to Microsoft. If a Windows trace session enables ONNX Runtime's event provider again, or asks it for its state, while voice detection is running, more than the start-up events can be written: in our test, entries for the runs of the voice detector with their number and total time, and, on the state request, also the model's file name (`silero_vad.onnx`) and technical details of the model. On a Mac, the ONNX Runtime package contains the address of a Microsoft telemetry server, so we infer that it can send telemetry. The app sets `ORT_DISABLE_TELEMETRY=1` before it loads the package, and ONNX Runtime's privacy notes say that this turns that sending off. We have not measured on a Mac what is actually sent.

**The window.** On a Mac it is drawn by the system's WebKit, and we have not examined what WebKit connects to. On Windows it is drawn by Microsoft's WebView2 runtime, which connects to Microsoft on its own while the app is open. In a test run with an idle window it fetched configuration from `config.edge.skype.com`, asked `edge.microsoft.com` about component updates and downloaded a file from `msedge.b.tlu.dl.delivery.mp.microsoft.com`. This app does not control those connections, and we did not examine what they carry. WebView2's diagnostic data follows your Windows settings and [Microsoft's description of it](https://learn.microsoft.com/microsoft-edge/webview2/concepts/data-privacy).
