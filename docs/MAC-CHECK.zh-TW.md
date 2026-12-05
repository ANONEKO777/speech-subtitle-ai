# 在你的 Mac 上驗收（whisper-cli 與 FFmpeg 內附版）

需要：Apple 晶片（M1 以後）、macOS 14.0 以上。不需要安裝 Homebrew、FFmpeg 或 whisper。
下面的步驟還沒有在你的 Mac 上跑過；GitHub 的 macOS 機器跑過的範圍見 `docs/MACOS.md`。

## 1. 取得安裝檔

1. 打開這個專案的 **Releases** 頁面，在要驗收的版本下方 **Assets** 下載
   `Video-Subtitle-Translator_<版本>_aarch64.dmg`。草稿版本要先登入有權限的 GitHub 帳號才看得到。
2. 要核對下載的檔案，在「終端機」執行 `shasum -a 256 <檔名>`，結果要和同一頁
   `SHA256SUMS.txt` 裡那個檔案的那一行相同。

還沒有任何發行版本、或要驗收還沒發行的分支時：打開 **Actions**，左側選 **mac bundle**，點
**Run workflow**（選分支），等它跑完（約半小時），在那次執行頁面下方 **Artifacts** 下載
`mac-app`，解壓縮得到 `.dmg`。

## 2. 安裝與第一次開啟

1. 打開 `.dmg`，把 **Video Subtitle Translator** 拖到「應用程式」。
2. 雙擊開啟。macOS 說無法驗證時按「完成」，到「系統設定 → 隱私權與安全性」往下捲，按「仍要打開」。
3. 如果顯示「已損毀」，或視窗開了但說後端沒有啟動，在「終端機」執行下面這行，再開一次：

   ```
   xattr -dr com.apple.quarantine "/Applications/Video Subtitle Translator.app"
   ```

## 3. 檢查

1. 第一次使用的畫面按「下載並開始」，等下載與自檢完成。下載清單裡不應該有 whisper-cli。
2. 「設定 → 模型與執行環境」：whisper.cpp 那一列顯示「內附於 App，不需要另外安裝」。
3. 「設定」的「第三方授權」：FFmpeg 那段寫「App 內附 FFmpeg 8.1」與 LGPL-2.1-or-later。
4. 按「選擇檔案」匯入一支一兩分鐘的英文影片，按「匯入」，等字幕完成後播放。
5. 匯出「MP4 燒入字幕（整部）」，用 QuickTime 打開：中文字要正常顯示（黑體），沒有方塊。
6. 按截圖（S），確認有存出圖片。
7. 想看日文：在播放畫面按「新增字幕語言」選日文，完成後再匯出一次「MP4 燒入字幕（整部）」。
   假名與漢字都要顯示出來，句號「。」要在左下角。
8. 按 Cmd+Q 結束，然後在終端機執行下面這行。應該什麼都不印：

   ```
   ps aux | grep -E "vst-backend|whisper-cli|llama-server|ffmpeg" | grep -v grep
   ```

## 4. 檢查更新（這部分只在 GitHub 的機器上驗過檔案替換）

1. 不要把 App 拖到「應用程式」，直接在打開的 `.dmg` 視窗裡啟動它，到「設定」按「檢查更新」：
   應該說 macOS 正在從唯讀的位置執行，要拖到「應用程式」。看完後按 Cmd+Q 結束。
2. 從「應用程式」啟動，按「檢查更新」。還沒有任何公開的發行版本時，會顯示拿不到更新資訊，這是正常的。
3. 等有比你安裝的版本更新的公開發行版本時：按「下載並安裝」。App 應該自己結束再打開，版本號變成新的，
   專案都還在。請回報：有沒有跳出密碼視窗、macOS 有沒有再擋一次、有沒有重新詢問權限。

## 5. 有問題時請傳回

- 卡在哪一步、畫面截圖。
- 用終端機啟動 App 後印出的訊息：

  ```
  "/Applications/Video Subtitle Translator.app/Contents/MacOS/video-subtitle-translator"
  ```
