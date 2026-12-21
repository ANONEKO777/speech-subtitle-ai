import type { errors as en } from "../en/errors";

export const errors = {
  "errors.jobRunning": "這部影片正在處理中，請等它完成後再試。",
  "errors.backendLost": "與背景服務的連線中斷，這次處理停了。程式會自行重新啟動背景服務，不需要重新開啟程式。已完成的步驟會保留，從下方清單再次選這部影片就能繼續。",
  "errors.updateUnreadable": "更新檢查回傳了看不懂的結果。",
  "errors.updateIncomplete": "更新沒有完成。",
  "errors.fileUnopenable": "無法開啟這個檔案：{file}。請確認檔案還在原本的位置，而且你有讀取它的權限。",
  "errors.mediaUnreadable": "無法把 {file} 當成影片或音訊檔讀取。檔案可能已損壞或不完整，或者根本不是影片。",
  "errors.audioUnextracted": "無法從 {file} 取出聲音。檔案可能已損壞，或電腦的記憶體或磁碟空間不足。",
  "errors.componentsMissing": "需要的元件尚未安裝，可能缺少或仍在下載中。請到「設定」查看並下載。",
  "errors.componentsDamaged": "需要的元件已損壞，無法載入。請到「設定」，對該元件使用「修復」或「重新下載」。",
  "errors.noSound": "{file} 裡沒有聲音，所以做不出字幕。請改用有聲音的影片或音訊檔。",
  "errors.hostUnreachable": "連不上 {host}",
  "errors.details": "技術細節",
  "errors.openSettings": "前往設定",
  "errors.windowFailed": "這個畫面出了問題。已完成的成果都有保存，重新載入視窗就能繼續。",
  "errors.reload": "重新載入",
} satisfies Record<keyof typeof en, string>;
