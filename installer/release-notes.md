${NOTES}

## Install on Windows

1. Download `${INSTALLER}` below.
2. Open it. It installs for your Windows account only and needs no administrator rights.
3. The first time you use a feature, the app downloads the speech and language models it needs.

The installer is not code-signed yet, so Windows may warn you:

- **Microsoft Edge** may say the file "isn't commonly downloaded". Open the downloads list, select **...** on the file, select **Keep**, then **Show more** and **Keep anyway**.
- **SmartScreen** may show "Windows protected your PC". Select **More info**, then **Run anyway**.

To check the download, run `Get-FileHash <file name>` in PowerShell and compare the result with the line for that file in `SHA256SUMS.txt`.

Already installed? Open **Settings** in the app and check for updates. The update is checked against its signature before it installs.

## Install on a Mac (Apple silicon, macOS 14 or later)

1. Download `${DMG}` below, open it, and drag **Yimu** to **Applications**.
2. Open it. macOS says that it cannot verify the app. Select **Done**, open **System Settings**, then **Privacy & Security**, and select **Open Anyway**.

The Mac app is signed ad hoc and not notarized by Apple. It is built and tried on GitHub's macOS runners. To check the download, run `shasum -a 256 <file name>` in Terminal and compare the result with `SHA256SUMS.txt`. `${SOURCES}` holds the exact sources of FFmpeg, its libraries and whisper.cpp as built into the app.

Already installed? Check for updates on the **Settings** page of the app. If it says that macOS runs the app from a read-only place, drag it into **Applications** and open it from there.

Source code: https://github.com/ANONEKO777/speech-subtitle-ai (AGPL-3.0-or-later). Third-party licenses are in `THIRD_PARTY.md`, in the install folder on Windows and in `Contents/Resources` inside the app on a Mac.

## 在 Windows 上安裝（繁體中文）

1. 下載下方的 `${INSTALLER}`。
2. 打開它。程式只安裝在你自己的 Windows 帳號下，不需要系統管理員權限。
3. 第一次使用某個功能時，App 會下載需要的語音和語言模型。

安裝檔目前還沒有程式碼簽章，所以 Windows 可能會跳出警告：

- **Microsoft Edge** 可能顯示「不常下載」。打開下載清單，在檔案上按「**...**」，按「**保留**」，再按「**顯示更多**」和「**仍要保留**」。
- **SmartScreen** 可能顯示「Windows 已保護您的電腦」。按「**其他資訊**」，再按「**仍要執行**」。

要核對下載的檔案，可以在 PowerShell 執行 `Get-FileHash <檔名>`，把結果和 `SHA256SUMS.txt` 裡同一個檔案的那一行比對。

已經安裝過了？在 App 的「**設定**」頁檢查更新。更新檔會先核對簽章才安裝。

## 在 Mac 上安裝（繁體中文，Apple 晶片，macOS 14 以上）

1. 下載下方的 `${DMG}`，打開後把 **Yimu** 拖到「**應用程式**」。
2. 打開 App。macOS 會說無法驗證：按「**完成**」，到「**系統設定**」的「**隱私權與安全性**」，按「**強制打開**」。

Mac 版只做了 ad hoc 簽章，沒有經過 Apple 公證，是在 GitHub 的 macOS 機器上建置與試跑的。要核對下載的檔案，在「終端機」執行 `shasum -a 256 <檔名>`，和 `SHA256SUMS.txt` 比對。`${SOURCES}` 是 App 內 FFmpeg、它的函式庫與 whisper.cpp 的確切原始碼。

已經安裝過了？在 App 的「**設定**」頁檢查更新。如果它說 macOS 正在從唯讀的位置執行，請把 App 拖到「**應用程式**」，從那裡打開。

原始碼：https://github.com/ANONEKO777/speech-subtitle-ai（AGPL-3.0-or-later）。第三方授權在 `THIRD_PARTY.md`：Windows 在安裝資料夾裡，Mac 在 App 裡的 `Contents/Resources`。
