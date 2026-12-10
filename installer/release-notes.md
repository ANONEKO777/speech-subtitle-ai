${NOTES}

## Install on Windows

1. Download `${INSTALLER}` below.
2. Open it. It installs for your Windows account only and needs no administrator rights.
3. When you start the app with no models installed, a setup wizard checks your PC and offers to download the speech and language models and the programs that run them. It downloads them only after you agree, and you can also do it later in **Settings**. If the wizard says the Microsoft Visual C++ runtime is missing, follow its link first.

You need 64-bit Windows (tested on Windows 11), an NVIDIA GPU with at least 16 GB of memory for the default setup, and about 12 GB of free disk space for its downloads. Setups for an 8 GB GPU and for the CPU alone exist, but have not been run on matching hardware yet.

The installer is not code-signed yet, so Windows may warn you:

- **Microsoft Edge** may say the file "isn't commonly downloaded". Open the downloads list, select **...** on the file, select **Keep**, then **Show more** and **Keep anyway**.
- **SmartScreen** may show "Windows protected your PC". Select **More info**, then **Run anyway**.

To check the download, run `Get-FileHash <file name>` in PowerShell and compare the result with the line for that file in `SHA256SUMS.txt`. `${WINDOWS_SOURCES}` holds the exact sources of FFmpeg, its libraries and whisper.cpp as built into the installer.

**Updating.** The app tells you when a newer version is out, and you can also check in **Settings**. The update is checked against its signature before it installs. A 0.1.0 build that you installed by hand cannot update itself, because the update signing key changed: download and run the installer above once. If it asks you to uninstall the old version, leave the box that deletes downloaded data unticked, and your models and projects stay.

## Install on a Mac (Apple silicon, macOS 14 or later)

1. Download `${DMG}` below, open it, and drag **Yimu** to **Applications**.
2. Open it. macOS says that it cannot verify the app. On macOS 15 or later, select **Done**, open **System Settings**, then **Privacy & Security**, and select **Open Anyway**. On macOS 14, right-click (or Control-click) the app in Finder, choose **Open**, then select **Open** in the window that appears. You do this once.
3. The setup wizard works as on Windows. It downloads the models that suit your Mac.

A Mac with 32 GB of memory or more is what the default setup is made for. A Mac with 16 GB uses a smaller setting, and a Mac with less than 16 GB is advised to use a cloud model. Those limits are design choices, not measurements.

The Mac app is signed ad hoc and not notarized by Apple. It is built and tried on GitHub's macOS runners. The project owner has run the app on one Mac (install, first start, translation, language detection, delete, icon color, re-recognize and a Chinese talk). No other Mac or macOS version has been tried. To check the download, run `shasum -a 256 <file name>` in Terminal and compare the result with `SHA256SUMS.txt`. `${SOURCES}` holds the exact sources of FFmpeg, its libraries and whisper.cpp as built into the app.

**Updating.** The app tells you when a newer version is out, and you can also check in **Settings**. If it says that macOS runs the app from a read-only place, drag it into **Applications** and open it from there. On that Mac, the in-app update from an earlier trial build to a newer version worked. No other Mac has tried it. If an update fails, install the newer disk image by hand: your projects and models stay.

## Install on Linux (64-bit x86, Ubuntu 22.04 or Debian 12 and later)

Which file to take: on Ubuntu, Debian and distributions built on them, take the `.deb`, and apt installs the libraries it needs. On another distribution, Fedora and openSUSE included, take the AppImage. It carries its own WebKitGTK and GTK and runs without installing.

1. On Ubuntu or Debian, download `${DEB}` below and run `sudo apt install ./${DEB}`. On another distribution, download `${APPIMAGE}`, make it executable with `chmod +x`, and run it (it needs FUSE 2: `libfuse2`, or `libfuse2t64` on Ubuntu 24.04).
2. Install the Vulkan driver of your graphics card (`mesa-vulkan-drivers` for AMD and Intel, the NVIDIA driver for NVIDIA). Without one the app runs on the CPU.
3. The setup wizard works as on Windows.

**Nobody on the project has a Linux PC.** The Linux app is built and tried only on GitHub's Ubuntu 22.04 runners, without a GPU and without a screen. It has not been run on a real Linux desktop or graphics card, Wayland and video playback in the window have not been tried, and there are no speed figures. To check the download, run `sha256sum <file name>` and compare the result with `SHA256SUMS.txt`. What the runner proves is in `docs/LINUX.md` in the source. `${LINUX_SOURCES}` holds the exact sources of FFmpeg, its libraries and whisper.cpp as built into the app, and the Ubuntu source packages of the system libraries inside the AppImage.

**Updating.** The AppImage replaces its own file, which must be writable by you. The `.deb` installs the newer `.deb` with `pkexec`, which asks for your password; this has not been tried yet. If an update fails, install the newer file by hand: your projects and models stay.

Source code: https://github.com/ANONEKO777/speech-subtitle-ai (AGPL-3.0-or-later). Third-party licenses are in `THIRD_PARTY.md`, in the install folder on Windows, in `Contents/Resources` inside the app on a Mac, and in `/usr/lib/Yimu` on Linux.

## 在 Windows 上安裝（繁體中文）

1. 下載下方的 `${INSTALLER}`。
2. 打開它。程式只安裝在你自己的 Windows 帳號下，不需要系統管理員權限。
3. 啟動時如果還沒有安裝任何模型，設定精靈會檢查你的電腦，並提議下載語音和語言模型，以及執行它們的程式。你同意之後才會下載，也可以之後到「**設定**」再下載。如果精靈說缺少 Microsoft Visual C++ 可轉散發套件，請先照它的連結安裝。

需要 64 位元 Windows（在 Windows 11 上測試過）；預設設定需要至少 16 GB 顯示記憶體的 NVIDIA 顯示卡，下載的內容約占 12 GB 磁碟空間。另有 8 GB 顯示卡和只用 CPU 的設定，但還沒有在對應的硬體上實際跑過。

安裝檔目前還沒有程式碼簽章，所以 Windows 可能會跳出警告：

- **Microsoft Edge** 可能顯示「不常下載」。打開下載清單，在檔案上按「**...**」，按「**保留**」，再按「**顯示更多**」和「**仍要保留**」。
- **SmartScreen** 可能顯示「Windows 已保護您的電腦」。按「**其他資訊**」，再按「**仍要執行**」。

要核對下載的檔案，可以在 PowerShell 執行 `Get-FileHash <檔名>`，把結果和 `SHA256SUMS.txt` 裡同一個檔案的那一行比對。 `${WINDOWS_SOURCES}` 裡有安裝檔所含的 FFmpeg、它用到的函式庫和 whisper.cpp 的完整原始碼。

**更新。** 有新版時 App 會提示你，也可以到「**設定**」頁檢查更新。更新檔會先核對簽章才安裝。手動安裝過 0.1.0 的人無法在 App 內更新，因為更新簽章金鑰換了：請下載上面的安裝檔手動執行一次。安裝時如果要你先解除安裝舊版，刪除已下載資料的選項請保持不勾選，模型和專案就會保留。

## 在 Mac 上安裝（繁體中文，Apple 晶片，macOS 14 以上）

1. 下載下方的 `${DMG}`，打開後把 **Yimu** 拖到「**應用程式**」。
2. 打開 App。macOS 會說無法驗證。macOS 15 以上：按「**完成**」，到「**系統設定**」的「**隱私權與安全性**」，按「**強制打開**」。macOS 14：在 Finder 對 App 按右鍵（或按住 Control 再點），選「**打開**」，再按視窗裡的「**打開**」。這只需要做一次。
3. 設定精靈的做法和 Windows 一樣，會下載適合你的 Mac 的模型。

預設設定是為 32 GB 以上記憶體的 Mac 做的。16 GB 的 Mac 用較小的設定，不到 16 GB 的 Mac 建議改用雲端模型。這些門檻是設計上的選擇，不是量測的結果。

Mac 版只做了 ad hoc 簽章，沒有經過 Apple 公證，是在 GitHub 的 macOS 機器上建置與試跑的。專案作者另外在一台 Mac 上試過安裝、第一次啟動、翻譯、語言偵測、刪除、圖示顏色、重新辨識和中文影片，其他 Mac 和 macOS 版本都沒有試過。要核對下載的檔案，在「終端機」執行 `shasum -a 256 <檔名>`，和 `SHA256SUMS.txt` 比對。`${SOURCES}` 是 App 內 FFmpeg、它的函式庫與 whisper.cpp 的確切原始碼。

**更新。** 有新版時 App 會提示你，也可以到「**設定**」頁檢查更新。如果它說 macOS 正在從唯讀的位置執行，請把 App 拖到「**應用程式**」，從那裡打開。在那一台 Mac 上，從較早的試用建置用 App 內更新到較新的版本，已經成功。其他 Mac 還沒有試過。如果更新失敗，請手動安裝較新的磁碟映像檔：專案和模型都會保留。

## 在 Linux 上安裝（繁體中文，64 位元 x86，Ubuntu 22.04、Debian 12 以後）

要下載哪一個：Ubuntu、Debian 和以它們為基礎的發行版請用 `.deb`，apt 會一併安裝它需要的函式庫。其他發行版（包括 Fedora 和 openSUSE）請用 AppImage，它自帶 WebKitGTK 和 GTK，不用安裝就能執行。

1. 在 Ubuntu 或 Debian 上，下載下方的 `${DEB}`，執行 `sudo apt install ./${DEB}`。在其他發行版上，下載 `${APPIMAGE}`，用 `chmod +x` 讓它可以執行，再執行它（需要 FUSE 2：`libfuse2`，Ubuntu 24.04 上是 `libfuse2t64`）。
2. 安裝顯示卡的 Vulkan 驅動程式（AMD 與 Intel 用 `mesa-vulkan-drivers`，NVIDIA 用 NVIDIA 驅動程式）。沒有的話，App 會用 CPU 執行。
3. 設定精靈的做法和 Windows 一樣。

**專案裡沒有人有 Linux 電腦。** Linux 版只在 GitHub 的 Ubuntu 22.04 機器上建置與試跑，沒有顯示卡，也沒有螢幕。它沒有在真正的 Linux 桌面或顯示卡上執行過，Wayland 和視窗裡的影片播放也沒有試過，也沒有速度數據。要核對下載的檔案，執行 `sha256sum <檔名>`，和 `SHA256SUMS.txt` 比對。機器證明了什麼，見原始碼裡的 `docs/LINUX.md`。 `${LINUX_SOURCES}` 裡有 App 所含的 FFmpeg、它用到的函式庫和 whisper.cpp 的完整原始碼，以及 AppImage 裡系統函式庫的 Ubuntu 原始碼套件。

**更新。** AppImage 會換掉它自己的檔案，所以那個檔案必須是你可以寫入的。`.deb` 會用 `pkexec` 安裝較新的 `.deb`，會要你輸入密碼；這還沒有試過。如果更新失敗，請手動安裝較新的檔案：專案和模型都會保留。

原始碼：https://github.com/ANONEKO777/speech-subtitle-ai （AGPL-3.0-or-later）。第三方授權在 `THIRD_PARTY.md`：Windows 在安裝資料夾裡，Mac 在 App 裡的 `Contents/Resources`，Linux 在 `/usr/lib/Yimu`。
