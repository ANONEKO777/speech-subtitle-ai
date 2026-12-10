# Windows installer

`powershell -File installer/build.ps1` builds the per-user NSIS installer (no admin rights). It needs Rust (`~/.cargo/bin`), Node, `uv` (see Packed Python), and network access for the pinned Python, the FFmpeg zip, NSIS and the WebView2 bootstrapper on the first run.

Steps: PyInstaller makes the backend folder (`sidecar.spec`, no PyTorch, no CUDA), the pinned LGPL FFmpeg is downloaded, hash-checked, checked for `--enable-gpl` and `--enable-nonfree`, and checked for libraries without a license entry, then `tauri build --bundles nsis` packs the shell, front end, backend, FFmpeg and licenses (`tauri.bundle.conf.json` adds the two build folders). The script fails above 150 MB and runs `tests/test_package_contents.py` against the installer.

Output: `installer/build/release` holds the installer and `SHA256SUMS.txt`. `build.ps1` signs nothing: `installer/sign.ps1` then adds the installer's `.sig` and, when `-UpdateBaseUrl` is given, `latest.json`, and rewrites `SHA256SUMS.txt`. Tauri's own output stays in `app/src-tauri/target/release/bundle/nsis`, and `installer/build/size.txt` records the size.

## Packed Python

`installer/python.json` names the CPython the backend is packed from, the OpenSSL and SQLite it carries, and the `uv` version that knows that build. `build.ps1` asks `uv` for that managed Python, never one installed on the machine, and replaces the repository's `.venv` when it holds another. `installer/check_python.py` stops the build when the version, OpenSSL or SQLite differ, or when a Python, OpenSSL or SQLite DLL in the packed backend is not that Python's own file. A local build needs `uv` at that version or newer (`uv self update`). `build.ps1 -AnyPython` skips the pin for a local trial build; the release workflow never passes it.

To move to a newer Python: set `uv` and `python` in `python.json` (and the same `uv` version in `.github/workflows/release.yml`, which `tests/test_release_workflow.py` compares), run the check as `build.ps1` does, and copy in the `openssl` and `sqlite` versions it reports.

## FFmpeg pin

`installer/ffmpeg.json` names the BtbN build: its release tag, zip, SHA-256 and FFmpeg commit. BtbN deletes daily builds after a few weeks and keeps the month-end ones, so pin a month-end tag (`autobuild-YYYY-MM-DD-...` on the last day of a month). `build.ps1` downloads the zip from BtbN, else from this repository's release named in `mirror_release`, and keeps it only when the hash matches. When neither source has it, the build stops and names both addresses.

To keep a copy in this repository, run `installer/mirror_ffmpeg.ps1` after a build. It prints the `gh` command it would run; `-Upload` runs it. The copy is a pre-release, so it never becomes the release the updater reads.

To move to a newer build:

1. Pick the `win64-lgpl-shared-8.1` zip of a month-end tag at https://github.com/BtbN/FFmpeg-Builds/releases and copy the SHA-256 that GitHub shows for it. A new FFmpeg major version changes the DLL names in `build.ps1` and `THIRD_PARTY.md`.
2. Update `installer/ffmpeg.json` and the build, commit and corresponding source lines in `installer/THIRD_PARTY.md` (and `installer/source-pins.json`, which names the commits of FFmpeg and BtbN's scripts that the source zips are collected at), and `FFMPEG_SOURCE_URL` in `app/src/settings/LicensesSection.tsx`. `tests/test_ffmpeg_pin.py` fails until they agree.
3. Run `build.ps1`. It stops when the build enables a library that `fetch_ffmpeg_licenses.py` has no license entry for. Add the entry, run `uv run python installer/fetch_ffmpeg_licenses.py`, and review the diff of `installer/licenses/FFmpeg-external-libraries.txt`.

## Updater signing key

The installer is signed for the Tauri updater with a password-protected key kept outside the repository: minisign key id `501D2BFE8D7BD4B3`, by default at `~/.tauri/video-subtitle-translator-v2.key`. Its public half (`.key.pub`) is the `pubkey` in `app/src-tauri/tauri.conf.json`. Only `installer/sign.ps1` gets it: pass another path with `-Key` (or the key's text in `TAURI_SIGNING_PRIVATE_KEY`), and the password in `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`. `build.ps1` refuses to run while any `TAURI_SIGNING_PRIVATE_KEY*` variable is set, because everything it starts would see it. `sign.ps1` runs `tauri signer sign --app-version <version>` on the finished installer; the app and `check_release_files.py` refuse a signature that does not name the version. The release workflow reads both from the `release` environment, as the secrets `TAURI_SIGNING_PRIVATE_KEY` and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`. The operator made the key and set up that environment on 2026-11-28 (`docs/RELEASE-KEY.zh-TW.md`). Never commit the key.

The key used before, id `6B4A3984C4140F4D` at `~/.tauri/video-subtitle-translator.key` without a password, signed the 0.1.0 builds. Those installs trust only it, so they cannot update to a build signed with the new key and need one manual install of a newer build. The old key stays until no installed copy needs it.

The installer `build.ps1` leaves installs normally but cannot be offered as an update until it is signed.

## Versions

`version` in `app/src-tauri/tauri.conf.json` is the app version. `package.json`, `Cargo.toml`, `pyproject.toml` and their lock files carry copies. `python scripts/version.py --set X.Y.Z` writes all of them, and `tests/test_version.py` fails when they disagree.

## Releases

`.github/workflows/release.yml` builds releases.

- **A tag `vX.Y.Z`** (the version in `tauri.conf.json`) checks the versions, runs the CI tests, and builds the Windows installer on `windows-latest`, the Mac app through `mac-bundle.yml` and the Linux AppImage and `.deb` through `linux-bundle.yml` with no cache, in jobs that hold no secret. The `sign` job on a fresh runner, the only one in the `release` environment, installs the Tauri CLI from the lock file with no package script run, adds the Mac files (`scripts/mac_release.py`) and the Linux files (`scripts/linux_release.py`) to the release folder, signs every update with `sign.ps1` in the one step that reads the key, and checks the files with `scripts/check_release_files.py --mac --linux`. A last job creates a **draft** release with the installer, the Mac disk image, the Mac update archive (`.app.tar.gz`), the Linux `.AppImage` and `.deb`, the four `.sig` files, `latest.json` (`windows-x86_64`, `darwin-aarch64`, `linux-x86_64` for the AppImage and `linux-x86_64-deb` for the `.deb`), three zips with the exact sources of FFmpeg, its libraries and whisper.cpp, one for each system (`Yimu_<version>_macos-sources.zip`, `_windows-sources.zip` and `_linux-sources.zip`, which also holds the Ubuntu source packages of the system libraries inside the AppImage), and `SHA256SUMS.txt`. The LGPL parts of the apps may not be published without those zips, so the check refuses a release folder that lacks one. `scripts/release_sources.py` collects the Windows and Linux ones in CI, in the `windows-sources` job of `release.yml` and at the end of `linux-bundle.yml`: it runs BtbN's own download steps for the pinned commit in `installer/source-pins.json`, so a library is fetched the way BtbN fetched it, and `scripts/source_release.py` zips the folders in the `sign` job. The first run of a new pin takes about an hour; read its `README.txt` and size in the job log. The release text comes from `installer/release-notes.md`, with the annotated tag's message at the top; that message is also the `notes` in `latest.json`, which the app shows with the update. Nobody sees the draft, and no app finds it, until the operator presses Publish.
- **A pull request** that touches the release files or the app builds the same way, keeps the unsigned installer for 3 days as the workflow artifact `unsigned-installer-<version>`, and rehearses the signing job: it makes a throwaway key in the run, signs every update with `sign.ps1`, and checks that `check_release_files.py --mac --linux --pubkey` accepts the result with that key and that the check against `tauri.conf.json` refuses every signature. Nothing signed in a rehearsal is kept. It reads no secret and creates no release. `mac-bundle.yml` also installs the update archive over a copy of the app with the app's own updater, signed with another key made in the run. It has no pull request trigger of its own, so the Mac app is built once. `linux-bundle.yml` works the same way for Linux on `ubuntu-22.04`: it builds the AppImage and the `.deb`, starts the packaged backend, runs `whisper-cli` and llama.cpp on Vulkan (Mesa's lavapipe, as the runner has no GPU), opens both under Xvfb with a screenshot, and lets the app's updater replace a stand-in AppImage signed with a key made in the run (`docs/LINUX.md`). The Linux AppImage is packed by `tauri build`, which would download AppRun, linuxdeploy and linuxdeploy-plugin-appimage from names whose files can be replaced, and whose appimagetool would fetch the AppImage runtime, the program at the start of every AppImage, the same way. `scripts/linux/pin_bundler_tools.py` puts fixed releases of those files, checked against the SHA-256 values in `installer/linux-bundler-tools.json`, where the bundler looks first, hands the plugin the pinned runtime, and fails the build when the bundler's log shows a download, when its tool folder holds another file, or when the AppImage does not start with the pinned runtime. Nobody on the project has a Linux PC, so these runs are the only Linux the app is tried on.

To make a release:

1. `python scripts/version.py --set X.Y.Z`, commit, merge to `main`.
2. Write the tag message in `docs/release-notes/vX.Y.Z.md`, Traditional Chinese first, then English. It is shown as plain text in the update prompt and at the top of the release page, so do not start a line with `#` (git may read it as a comment). Run `git tag -a vX.Y.Z -F docs/release-notes/vX.Y.Z.md` on that commit, then `git push origin vX.Y.Z`.
3. Approve the `release` environment when GitHub asks, which is after the three builds, before the signing job. Approve within 14 days: the signing job downloads the unsigned installer, the Mac files and the Linux files, which are kept that long, so a later approval finds them expired and the job fails. Then use **Re-run all jobs** on that run, which builds them again.
   If any build fails, including the Linux one, the signing job does not start and nothing is released, because it needs all of them to succeed. Open the failed job, then use **Re-run failed jobs**: that runs only what failed (the Linux build takes up to 90 minutes without its cache), and the signing job follows. Approve the `release` environment again if GitHub asks.
4. Read the draft release, then press Publish.

A tag that does not equal the version stops the workflow before the build. To build again for the same tag, delete its draft release first. The release builds use no dependency cache, so a cache written by a pull request cannot reach a signed build.

Before the draft, `check_release_files.py` verifies the `.sig` against `plugins.updater.pubkey` in `tauri.conf.json`, as the app's updater does, so a release signed with any other key stops there with both key ids named. It takes a `latest.json` only in the shape `sign.ps1` writes, with an `X.Y.Z` style version, an RFC 3339 `pub_date` and an https address, because the updater refuses more than the fields it uses.

## Updates

On a Mac the check, the banner and the settings page are the same; the update is the `.app.tar.gz` that `latest.json` names for `darwin-aarch64`, the app replaces its own files and starts again, and a copy that macOS runs from a read-only place is told to move to Applications (`docs/MACOS.md`, "Updating"). On Linux the check is the same too; an AppImage downloads the AppImage that `latest.json` names for `linux-x86_64` and writes it over its own file, and an installed `.deb` downloads the `.deb` named for `linux-x86_64-deb` and installs it with `pkexec dpkg -i` (`docs/LINUX.md`, "Updating"). The rest of this section describes Windows.

On Windows the app checks for updates at start, in the background, at most once a day, unless the person turns off 啟動時檢查更新 on the settings page, and whenever they press 檢查更新 there. A check at start that fails says nothing; the settings page shows the last failure. A newer version appears in a banner with 下載並安裝, 稍後 and 略過此版本, and nothing downloads or installs without a click. The banner and the settings page refuse to install while work runs that the install would cut off, because the installer stops the backend: a video or the batch being processed, a burn-in export, a model or runtime download, a models-folder move or a self-test. The window follows the video and the batch itself and asks the backend for the rest (`GET /api/work`), once more right before it starts the installer. The backend is stopped only when the installer is unpacked and about to start. If the installer cannot be unpacked or Windows does not start it, the app stays open with a working backend, says that the update did not finish, and the same button tries again. A check that finds a newer version than the one the banner showed shows that version and its notes, and waits for another click. The window keeps these preferences in its own storage (`vst.updates.v1`), not in `settings.json`, so an earlier build still reads `settings.json`. The check reads `latest.json` from the address in `plugins.updater.endpoints` in `app/src-tauri/tauri.conf.json`, downloads the installer it names, and checks its signature against the `pubkey` in the same file before offering 安裝並重新啟動.

The released app reads `https://github.com/ANONEKO777/speech-subtitle-ai/releases/latest/download/latest.json`, which GitHub serves from the newest published release that is not a pre-release. The release workflow checks that `endpoints` still names this repository. The address must work without signing in: an anonymous request has to get the JSON (or the installer) itself, not a login page. A page that is not JSON shows the person "更新來源回傳的不是更新資訊（網址可能已失效，或需要先登入）".

To publish a build by hand instead, run `powershell -File installer/build.ps1`, then set the key's password as above and run `powershell -File installer/sign.ps1 -UpdateBaseUrl https://<where the files will be>/ -Notes "<what changed>"`, then `python scripts/check_release_files.py installer/build/release <version>`. Upload everything in `installer/build/release` to that folder, and make `endpoints` point at `<UpdateBaseUrl>/latest.json`. GitHub turns spaces in a release file's name into dots, so `build.ps1` names the installer in that folder with hyphens instead and `latest.json` uses that name.

`VST_UPDATE_URL` replaces the configured address for one run (the e2e drivers use it). The public key still decides what installs.

### Testing the updater without the real key

`app/e2e/update-lanes.mjs` proves check, available, download and signature verification against a local server, and stops before installing. It needs an exe whose updater trusts a throwaway key and accepts `http://127.0.0.1`:

```
npx tauri signer generate -w <scratch>/test.key -p "" --ci
npx tauri build --no-bundle --config '{"plugins":{"updater":{"pubkey":"<contents of test.key.pub, base64 as in tauri.conf.json>","dangerousInsecureTransportProtocol":true}}}'
node app/e2e/update-lanes.mjs <exe> <shots> <scratch> <scratch>/test.key
```

The overlay is never committed. A real install of an update is not covered by it.
