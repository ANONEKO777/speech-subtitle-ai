import type { noticesTerms as en } from "../en/noticesTerms";

export const noticesTerms = {
  "notice.terms.noneOn": "這部影片沒有啟用任何專有名詞表：請先在「專有名詞表」啟用至少一個",
  "notice.terms.noneForLanguage": "啟用的專有名詞表沒有{lang}的譯名，無法用來修正",
  "notice.terms.invalid": "這個專有名詞表無法使用：{reason}",
  "notice.terms.unreadable": "無法讀取專有名詞表檔案：{error}",
  "notice.terms.unknownList": "找不到專有名詞表 {id}",
  "notice.terms.noReport": "沒有需要檢查的{lang}專有名詞修正",
} satisfies Record<keyof typeof en, string>;
