import type { errors as en } from "../en/errors";

export const errors = {
  "errors.jobRunning": "這部影片正在處理中，請等它完成後再試。",
  "errors.backendLost": "與背景服務的連線中斷，這次處理停了。程式會自行重新啟動背景服務，不需要重新開啟程式。已完成的步驟會保留，從下方清單再次選這部影片就能繼續。",
  "errors.updateUnreadable": "更新檢查回傳了看不懂的結果。",
  "errors.updateIncomplete": "更新沒有完成。",
} satisfies Record<keyof typeof en, string>;
