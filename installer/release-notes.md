${NOTES}

## Install on Windows

1. Download `${INSTALLER}` below.
2. Open it. It installs for your Windows account only and needs no administrator rights.
3. When you start the app with no models installed, a setup wizard checks your PC and offers to download the speech and language models and the programs that run them. It downloads them only after you agree, and you can also do it later in **Settings**.

You need 64-bit Windows (tested on Windows 11), an NVIDIA GPU with at least 16 GB of memory for the default setup, and about 12 GB of free disk space for its downloads. Setups for an 8 GB GPU and for the CPU alone exist, but have not been run on matching hardware yet.

The installer is not code-signed yet, so Windows may warn you:

- **Microsoft Edge** may say the file "isn't commonly downloaded". Open the downloads list, select **...** on the file, select **Keep**, then **Show more** and **Keep anyway**.
- **SmartScreen** may show "Windows protected your PC". Select **More info**, then **Run anyway**.

To check the download, run `Get-FileHash <file name>` in PowerShell and compare the result with the line for that file in `SHA256SUMS.txt`.

**Updating.** The app tells you when a newer version is out, and you can also check in **Settings**. The update is checked against its signature before it installs. A 0.1.0 build that you installed by hand cannot update itself, because the update signing key changed: download and run the installer above once. If it asks you to uninstall the old version, leave the box that deletes downloaded data unticked, and your models and projects stay.

Source code: https://github.com/ANONEKO777/speech-subtitle-ai (AGPL-3.0-or-later). Third-party licenses are in `THIRD_PARTY.md` in the install folder.

## 在 Windows 上安裝（繁體中文）

1. 下載下方的 `${INSTALLER}`。
2. 打開它。程式只安裝在你自己的 Windows 帳號下，不需要系統管理員權限。
3. 啟動時如果還沒有安裝任何模型，設定精靈會檢查你的電腦，並提議下載語音和語言模型，以及執行它們的程式。你同意之後才會下載，也可以之後到「**設定**」再下載。

需要 64 位元 Windows（在 Windows 11 上測試過）；預設設定需要至少 16 GB 顯示記憶體的 NVIDIA 顯示卡，下載的內容約占 12 GB 磁碟空間。另有 8 GB 顯示卡和只用 CPU 的設定，但還沒有在對應的硬體上實際跑過。

安裝檔目前還沒有程式碼簽章，所以 Windows 可能會跳出警告：

- **Microsoft Edge** 可能顯示「不常下載」。打開下載清單，在檔案上按「**...**」，按「**保留**」，再按「**顯示更多**」和「**仍要保留**」。
- **SmartScreen** 可能顯示「Windows 已保護您的電腦」。按「**其他資訊**」，再按「**仍要執行**」。

要核對下載的檔案，可以在 PowerShell 執行 `Get-FileHash <檔名>`，把結果和 `SHA256SUMS.txt` 裡同一個檔案的那一行比對。

**更新。** 有新版時 App 會提示你，也可以到「**設定**」頁檢查更新。更新檔會先核對簽章才安裝。手動安裝過 0.1.0 的人無法在 App 內更新，因為更新簽章金鑰換了：請下載上面的安裝檔手動執行一次。安裝時如果要你先解除安裝舊版，刪除已下載資料的選項請保持不勾選，模型和專案就會保留。

原始碼：https://github.com/ANONEKO777/speech-subtitle-ai（AGPL-3.0-or-later）。第三方授權在安裝資料夾裡的 `THIRD_PARTY.md`。
