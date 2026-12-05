import type { robustness as en } from "../en/robustness";

export const robustness = {
  "notice.service.diskFull": "磁碟空間不足，這個動作沒有完成。請清出一些磁碟空間後再試一次。（{error}）",
  "notice.service.operationFailed": "這台電腦無法完成某個檔案或系統操作，這個動作沒有完成：{error}",
} satisfies Record<keyof typeof en, string>;
