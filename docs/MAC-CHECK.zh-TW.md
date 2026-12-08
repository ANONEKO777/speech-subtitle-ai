# 在你的 Mac 上驗收（whisper-cli 與 FFmpeg 內附版）

需要：Apple 晶片（M1 以後）、macOS 14.0 以上。不需要安裝 Homebrew、FFmpeg 或 whisper。
下面的步驟還沒有在你的 Mac 上跑過；GitHub 的 macOS 機器跑過的範圍見 `docs/MACOS.md`。

## 1. 取得安裝檔

1. 登入 GitHub，打開這個專案的 **Actions**，左側選 **mac bundle**。
2. 點 **Run workflow**（分支選 `main`），等它跑完（約半小時）。
3. 打開那次執行，在頁面下方 **Artifacts** 下載 `mac-app`，解壓縮得到 `.dmg`。

## 2. 安裝與第一次開啟

1. 打開 `.dmg`，把 **Yimu** 拖到「應用程式」。
2. 雙擊開啟。macOS 說無法驗證時按「完成」，到「系統設定 → 隱私權與安全性」往下捲，按「仍要打開」。
3. 如果顯示「已損毀」，或視窗開了但說後端沒有啟動，在「終端機」執行下面這行，再開一次：

   ```
   xattr -dr com.apple.quarantine "/Applications/Yimu.app"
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

## 4. 有問題時請傳回

- 卡在哪一步、畫面截圖。
- 用終端機啟動 App 後印出的訊息：

  ```
  "/Applications/Yimu.app/Contents/MacOS/video-subtitle-translator"
  ```

## 圖示顏色（另外檢查）

Mac 上的換色只經過 GitHub 的建置，還沒有人在 Mac 上看過。

1. 「設定」→「App 圖示」，點「珊瑚紅與金」。Dock 的圖示要立刻變成紅色，畫面顯示「已套用。」。按住 Cmd 再按 Tab，看到的也要是紅色。
2. 再點「白與藍」和其他顏色：每次 Dock 都跟著變，大小和圓角要和原本的圖示一樣，沒有變大或變成方形。
3. 選一個非預設顏色後按 Cmd+Q。「應用程式」資料夾裡的 App，以及固定在 Dock 上的圖示，維持深藍色是正常的。
4. 再打開 App：Dock 要換成上次選的顏色（啟動時先看到深藍色是正常的），設定頁勾著同一個顏色。更新 App 之後也要保留。
5. 點「午夜藍與金」（預設）：Dock 回到深藍色。
