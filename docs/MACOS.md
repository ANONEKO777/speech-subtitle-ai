# The Mac app, and the backend from a terminal

Status: written on Windows. **On 2026-12-09 the project owner ran a 0.2.0 trial build on one Mac and
reported no problems** (install, first start, translation from Japanese and English, language
detection, delete, icon color, re-recognize, a Chinese talk); no other Mac or macOS version has been
tried. On 2026-12-10 the owner updated that Mac from a 0.1.0 trial build (made after the update key
changed, so it trusted the new key) to 0.2.0 with the in-app update, and it worked.
The disk image is built and
tried on a GitHub Apple-silicon runner ("What the runner proves" below); the check on a real Mac is
`docs/MAC-CHECK.zh-TW.md`. Speed and memory numbers do not exist yet: any figure you see in the
profiles is a design limit, not a measurement.

The desktop app carries FFmpeg and `whisper-cli` inside it, so a person who has the disk image
installs nothing else. Homebrew, CMake and the rest are needed only to run from a terminal
("Steps" below) or to build the app yourself ("Build the app").

## What is supported

- A Mac with Apple silicon (M1 or later). An Intel Mac is not supported: the program stops at
  start with one sentence that says so. Linux has its own app, described in `docs/LINUX.md`.
- macOS 14.0 or later: the NumPy modules and ONNX Runtime packed with the backend say that they
  need it. The programs the app downloads, llama.cpp and CrispASR, are checked on the runner not to
  ask for more. Nothing has been run on macOS 14 itself, and the macOS version of the owner's Mac is not recorded here.
- The default profile for a Mac with 32 GB or more of memory is `metal-32gb`: the speech model
  and the translation model run **one after the other**, never together. A second profile,
  `metal-32gb-parallel`, does the same today. It was meant to run both models at once, and the app
  does not do that, so there is no reason to choose it.
- A 16 GB Mac gets `metal-16gb` (the same order and the same translation context of 8192
  tokens, but no second speech engine). A Mac below 16 GB gets `apple-cpu`, which recommends a cloud model.
- Japanese talks use CrispASR with the Qwen3-ASR model, as on Windows.

Not available yet:

- Saving a cloud API key. The settings page refuses with a plain sentence. Use the local model
  (the default) or Ollama.
- Playing `.mkv`, `.avi` and similar files in the window. Not worked on.

## What is installed where

The app's data folder on a Mac is `~/Library/Application Support/video-subtitle-translator`
(set `VST_USER_DATA` to use another one). Inside it:

| Folder | Holds |
|---|---|
| `runtimes/llama.cpp-b12068-macos-metal/` | `llama-server`, downloaded (about 16 MB) |
| `runtimes/crispasr-v0.8.49-macos-metal/` | `crispasr`, downloaded (about 18 MB) |
| `runtimes/whispercpp-b5454-macos-metal/` | a `whisper-cli` you built yourself with the script below, if you did |
| `models/` | the model files, downloaded by the app |

whisper.cpp publishes no ready-made macOS program, so the app carries its own, built from a pinned
commit. `whisper-cli` is looked for in the runtimes folder above first, then inside the app, then on
`PATH`, then in `/opt/homebrew/bin` and `/usr/local/bin`. The Models page says where the one in use
came from. The app deletes only what is in its own runtimes folder, and "Check for updates" has
nothing to check for any of the others: the one inside the app changes with the app.

## Programs inside the app

`Contents/Resources` of the app holds:

| Folder | Holds |
|---|---|
| `backend/` | the Python backend, packed by PyInstaller |
| `ffmpeg/` | `ffmpeg` and `ffprobe`, with `BUILD.txt` and `LICENSES.txt` |
| `runtimes/whispercpp-b5454-macos-metal/` | `whisper-cli`, with `BUILD.txt` and `LICENSES.txt` |

Both programs are compiled from the sources pinned in `installer/mac-tools.json` by
`scripts/mac/build_media_tools.py`. FFmpeg is an LGPL-2.1-or-later build: no `--enable-gpl`, no
`--enable-nonfree`, no x264 or x265. It has libass (with FreeType, FriBidi, HarfBuzz and
libunibreak, linked in, finding fonts through Core Text), dav1d for AV1 and VideoToolbox for H.264.
No ready-made macOS arm64 FFmpeg of known origin without GPL parts was found, which is why it is
compiled. The notices are in `installer/THIRD_PARTY-macos.md`, which the app carries as
`THIRD_PARTY.md`. The exact sources are kept as the `mac-corresponding-source` artifact of the
build, and a release that carries the Mac app has to offer them too.

`scripts/mac/check_bundle.py` fails when any program or library in the app says it needs a newer
macOS than the app declares. It also fails when `ffmpeg`, `ffprobe` or `whisper-cli` imports a
symbol weakly (a macOS without it leaves it empty) and the name is not on its short list of imports
whose use is guarded by a version test.

Burned subtitles use fonts that ship with macOS: Heiti TC for Traditional Chinese, Heiti SC for
Simplified Chinese, Hiragino Sans for Japanese, Apple SD Gothic Neo for Korean, Thonburi for
Thai (whatever the language of the talk), and Arial for English, the other languages in Latin
letters and Russian. A translation in Latin letters with a
character Arial lacks, such as a name in kanji or the wide space of Japanese text, burns in Heiti TC
as a whole: on the runner libass found no font to fall back to from Arial for kanji. So does a
Russian translation with such a space. An English line of the spoken language is in
Arial even with kanji in it, which would then not be drawn (inferred, not changed here). PingFang
is not used. On macOS 15 it exists only in a format that the subtitle renderer (libass) cannot open,
and Chinese then burns as empty boxes without any error.

The window tells the backend where these folders are (`VST_BUNDLE_DIR`, `VST_FFMPEG_DIR`). Set
`VST_FFMPEG_DIR` yourself to use another FFmpeg.

## Steps

0. Check the Mac before you install anything. This reads the machine and changes nothing (no
   `sudo`, nothing written):

   ```
   bash scripts/mac/preflight.sh
   ```

   It prints the chip, macOS version, memory, free disk space and which tools are present (with
   versions), then one plain line per problem in Chinese and a last line with the count. Copy the
   whole block and send it back. It stops at once on an Intel Mac, on Linux, or in a terminal that
   runs under Rosetta. If you have no clone yet, copy `scripts/mac/preflight.sh` to the Mac by hand (AirDrop, a USB
   stick or a mail attachment) and run `bash preflight.sh`; it needs nothing else. It reports less
   than 20 GB of free disk as a problem; that limit is a rough allowance for the runtimes, the
   models and the build files, not a measured figure.
   It was written on Windows and tested only against fake `uname`, `sw_vers`, `sysctl` and `df`
   programs, not on a Mac.

1. Install the Xcode command line tools (gives you `git`, the compiler and Metal headers):

   ```
   xcode-select --install
   ```

2. Install Homebrew from <https://brew.sh> if you do not have it, then:

   ```
   brew install cmake ffmpeg uv
   ```

   `ffmpeg` and `ffprobe` are searched on `PATH` and in `/opt/homebrew/bin`. Burn-in needs an
   ffmpeg that has the VideoToolbox H.264 encoder; the Homebrew build is expected to (not checked). Node.js and Rust are
   needed only to build the desktop window (see "Build the app").

3. Get the code and the Python environment:

   ```
   git clone <the repository address> video-subtitle-translator
   cd video-subtitle-translator
   uv sync
   ```

4. Build `whisper-cli` (a few minutes, no `sudo`, writes only to a temporary folder and to the
   runtimes folder above):

   ```
   bash scripts/mac/build_whisper_cli.sh
   ```

   The script clones whisper.cpp at the tag the registry names (`b5454`), configures it with
   Metal and the shaders embedded, builds only `whisper-cli`, and copies it into place. To try
   another tag set `WHISPER_CPP_TAG=<tag>` before the command. The tag and the Metal switches
   have not been run by the author; if the build fails, the last lines of cmake's output say why.
   The first-run wizard, the hardware page and the Models page list this program as "在這台 Mac 上自行建置"
   (built on this Mac), with no size and not counted as a download, until the script has run.

5. Start the local service and download the runtimes and models for your profile. The service
   prints `READY port=<n> token=<t>`:

   ```
   uv run python -m backend.main
   ```

   In a second terminal, with that port and token:

   ```
   curl -s -X POST -H "Authorization: Bearer <t>" http://127.0.0.1:<n>/api/profile/download
   curl -s -H "Authorization: Bearer <t>" http://127.0.0.1:<n>/api/downloads
   ```

   The models are several gigabytes; the second command shows progress. Stop the service with
   Ctrl+C when the jobs are `done`.

6. Run a file:

   ```
   uv run python -m backend.cli talk.mp4 --lang zh-TW
   uv run python -m backend.cli talk.mp4 --source-lang ja
   ```

   `--cpu` keeps the speech and translation models off the GPU (the same programs, run on the
   CPU).

## Build the app

This makes `Yimu.app` and a `.dmg` disk image on your own Mac. Nothing here
needs `sudo` or an Apple account.

You only need this to change the app. A ready disk image is attached to each release that carries the
Mac app, with a zip of the exact sources of the programs inside it. The **mac bundle** workflow of
the repository also builds one on request (artifact `mac-app`).

1. Do steps 1 to 3 of "Steps" above (command line tools, Homebrew, the code and `uv sync`). Then
   install what only the build needs:

   ```
   brew install node cmake pkgconf uv
   curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
   ```

   Open a new Terminal window afterwards so `cargo` is on the path.

2. From the repository folder run:

   ```
   bash scripts/mac/build_app.sh
   ```

   It compiles FFmpeg and `whisper-cli` from the pinned sources (it downloads them and checks
   each hash or commit), packs the backend with PyInstaller, installs the frontend packages, runs
   `tauri build` for the `app` bundle, packs the disk image, and checks the app. The disk image opens
   on a window with the app on the left and `Applications` on the right; `scripts/mac/disk_image.py`
   writes that layout itself, because the disk image step of Tauri drives Finder and leaves the
   window unarranged on a build server. The first run compiles Rust and downloads packages: expect
   tens of minutes. It prints the two paths when it is done, under
   `app/src-tauri/target/release/bundle/` (`macos/` for the app, `dmg/` for the disk image).

3. To use it yourself, drag the `.app` from `bundle/macos/` into `Applications`. To pass it on,
   send the `.dmg`.

The app is signed **ad hoc** (no developer certificate). macOS accepts that for an app you built on
this Mac. For a copy that came from somewhere else (a download, a chat, an AirDrop), macOS treats
the app as from an unidentified developer and blocks the first start. That is expected.

### Open an app that macOS blocks (the first time only)

The steps differ a little between macOS versions. The idea is the same: you tell macOS once that you
trust this app.

- **macOS 15 (Sequoia) and later.** Open the app once (double-click). A window says the app cannot be
  checked. Click **Done**. Then open **System Settings**, **Privacy & Security**, scroll down to the
  line that names the app and click **Open Anyway**, enter your Mac password, and click **Open**.
- **macOS 14 (Sonoma).** In Finder, right-click (or Control-click) the app and choose
  **Open**, then click **Open** in the window that appears. A plain double-click does not offer that
  button.
- **If neither shows a button**, remove the "downloaded from the Internet" mark in Terminal and open
  the app again. This only affects the one app you name:

  ```
  xattr -dr com.apple.quarantine "/Applications/Yimu.app"
  ```

An app you built yourself with the script is not marked as downloaded, so it normally opens with a
plain double-click. These steps are from Apple's documented behavior, not from a run on your Mac:
the wording of the buttons may differ.

### If the app will not open

- "is damaged and can't be opened": the signature is broken. Run
  `codesign --verify --deep --strict --verbose=2 "/Applications/Yimu.app"`. If
  it fails, sign the app again with
  `codesign --force --deep --sign - "/Applications/Yimu.app"` and send back
  the output of both commands.
- The window opens and stays empty, or says the backend did not start: run the app from Terminal to
  see the backend's messages:
  `"/Applications/Yimu.app/Contents/MacOS/video-subtitle-translator"`.

### Updating

The app checks for a new version as it does on Windows: at start, at most once a day, unless you
turn that off on the settings page, and when you press "Check for updates". Nothing downloads or
installs without a click. The update is the release's `.app.tar.gz`, accepted only with a signature
that matches the key built into the app. The app stops its backend, puts the new files in its own
place and starts again. When your account may not write the folder that holds the app, macOS asks
for an administrator's name and password.

The app has to be somewhere it can be replaced. Opened from the disk image, or from where a browser
saved it without it being moved, macOS runs it from a read-only place, and the check says to drag
the app into the Applications folder and open it from there.

What is proven: on the runner, a test runs the updater library the app uses against a stand-in
`Yimu.app` folder, which holds a small text file where the program belongs and one other file. The
library replaces that folder with the contents of the archive the build packed, signed with a key
made for that run, and the ad hoc signature of the result verifies. No installed copy of the app is
replaced, and nothing is started. Tried once by hand: on 2026-12-10 the owner updated a Mac from a
0.1.0 trial build (made after the update key changed) to 0.2.0 with the in-app update, and it
worked. The owner did not write down what Gatekeeper said about the replaced app, the password
prompt, or whether macOS asked again for permissions the old copy had, and no other Mac has tried
it. If an update fails, install the newer disk image by hand. Your projects, models and runtimes are in
`~/Library/Application Support/video-subtitle-translator` and stay.

### What the build cannot promise

A copy of the app for other people. Without a paid Apple Developer account the app cannot be
notarized, so each person who receives it must do the "Open Anyway" steps above, and a later macOS
release may make them harder. A notarized build needs the paid account and is a separate step.

## Keyboard and menu

The app has the standard Mac menu bar that Tauri adds: the app menu with Quit (Cmd+Q) and Hide
(Cmd+H), a File menu with Close Window (Cmd+W), an Edit menu (Cmd+C, Cmd+V and the rest, so copy
and paste work in the page), and a Window menu. Closing the last window quits the app, as on
Windows, and stops the backend and every program it started.

## Child programs and quitting

A Mac has no kill-on-parent-exit. The backend stops `llama-server`, `whisper-cli`, `crispasr` and
`ffmpeg` when it exits normally and when it gets SIGTERM or SIGHUP. A `kill -9` of the backend
cannot be caught and leaves them running.

The desktop window covers that. It starts the backend as the leader of its own process group. When
you close the window or quit, it sends SIGTERM to the whole group, waits up to 2 seconds, then sends
SIGKILL to the group. If the window itself is killed (`kill -9`, or Force Quit), the backend notices
within about 2 seconds that the window's process is gone (the window passes its pid in
`VST_PARENT_PID`) and shuts down, which stops its children. A backend you start from Terminal has
no such variable and keeps running until you stop it. If something was killed hard anyway, check
`ps aux | grep -E "vst-backend|llama-server|whisper-cli|crispasr"`.

## Sleep and shutdown after a queue

"Sleep" runs `pmset sleepnow`. "Shut down" asks System Events to shut down, and macOS asks once
whether this app may control System Events. If you refuse, the machine does not shut down.

## What the runner proves

The **mac bundle** workflow builds the disk image on a GitHub runner (macOS 15, a virtual Apple M1
with 7 GB of memory), removes Homebrew's FFmpeg, and uses the app copied out of the disk image
(`scripts/mac/prove_bundle.py`; the report and pictures are the `mac-proof` artifact). It checks
that:

- the disk image holds the app, a link to `Applications`, its own volume icon and Finder settings
  that put the app on the left of `Applications` in a window with no toolbar or status bar (the
  picture `disk-image-window.png` in `mac-proof` shows it on the runner; taking it cannot fail the
  build);
- `codesign --verify --deep --strict` accepts the app, no program or library in it asks for a newer
  macOS than 14.0, the programs inside it (`ffmpeg`, `ffprobe`, `whisper-cli`) are arm64, load only
  libraries that macOS has and import nothing weakly beyond the listed guarded names, FFmpeg reports
  the LGPL, and the app's notices name every library packed beside the backend;
- the app downloads the llama.cpp and CrispASR runtimes, and no program or library in them asks for
  a newer macOS than 14.0 (they are not started);
- the packed backend lists the bundled `whisper-cli` as installed and downloads the speech models;
- a job with the default settings transcribes synthetic English speech and goes as far as the
  summary;
- `whisper-cli` on its own transcribes the same speech twice, once saying it uses the Metal device
  (the runner's virtual GPU) and once, with `-ng`, saying it uses no GPU;
- the bundled FFmpeg burns Traditional Chinese and Japanese subtitles into stills and into an
  exported H.264 video with sound (VideoToolbox), and libass finds a glyph for every character;
- lines in Traditional Chinese, Simplified Chinese, Japanese, Korean, Russian, Thai, Vietnamese,
  Spanish, French, German, Portuguese, Italian, Indonesian and English burn with every glyph
  found, the Russian line and those in Latin letters with Arial alone, on macOS 15 and again on
  macOS 26;
- the bundled FFmpeg decodes AV1, VP9 and HEVC;
- the updater library the app uses, run by a test, replaces a stand-in `Yimu.app` folder (not a
  working copy of the app) with the contents of the packed update archive, signed with a key made
  for the run, and the app it leaves has a signature that verifies and programs that pass the checks
  above that need no model;
- the window opens on the first-run page (macOS reads the page's heading in a photograph of the
  screen), starts the backend inside the app, and leaves nothing running when its process is ended
  with a signal.

The translation in that run is a stand-in that answers with fixed text, and no summary is made. The
run says nothing about quality or speed.

## What only a Mac can prove (P37d)

Nobody has checked the items below one by one on a Mac. The owner's run (see the status line at the top)
covered the app's own features, not this list:

- that `llama-server` and `crispasr` start and use Metal;
- that the downloaded programs run without a Gatekeeper prompt (downloads made by the app are
  not quarantined, but this was not tried);
- Qwen3-ASR quality and speed on Metal, and whether the Q8 model files load in this CrispASR;
- speed and memory of any stage on a real GPU, and whether the 36 GB default can run both models at
  once;
- the VideoToolbox quality value (`-q:v 65`) and the look of burned-in subtitles on your display;
- the self-test on Metal: the checks only start the programs, they do not yet look for the word
  "Metal" in their output;
- stopping a running model program after a signal;
- the window: the hardware page and the profile name for your memory size, playing a video, and
  that "show in folder" opens Finder (`open -R`);
- that the notification permission prompt appears when a queue ends, and that the notification
  shows;
- that the native folder dialog opens and returns the folder you pick;
- the "Open Anyway" steps on a downloaded copy;
- that a downloaded disk image opens on the same window with your macOS release, screen and Finder
  settings;
- that the app works when it is run straight from the disk image: macOS may start such an app from a
  randomised read-only copy (App Translocation), which can break the paths the app expects;
- that Cmd+Q and Cmd+W stop the backend (nothing left in `ps aux | grep vst-backend`), and that
  force-quitting the window ends the backend within a few seconds;
- whether the macOS web view (WebKit) plays the files and draws the page as the Windows one does.

Not run on a Mac that anyone owns: every line above, as a checklist. On 2026-12-09 the project owner ran a 0.2.0 trial build on one Mac and reported no problems with install, first start, translation from Japanese and English, language detection, delete, icon color, re-recognize and a Chinese talk. That check did not go through the list above line by line. On 2026-12-10 the owner updated that Mac from a 0.1.0 trial build to 0.2.0 with the in-app update, and it worked.
