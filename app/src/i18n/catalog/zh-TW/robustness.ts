import type { robustness as en } from "../en/robustness";

export const robustness = {
  "notice.service.diskFull": "磁碟空間不足，這個動作沒有完成。請清出一些磁碟空間後再試一次。（{error}）",
  "notice.service.operationFailed": "這台電腦無法完成某個檔案或系統操作，這個動作沒有完成：{error}",
  "notice.profile.why.gpuProbeFailed": "原因：無法檢查顯示卡（nvidia-smi 沒有回應），所以不使用 GPU 版的執行檔。",
  "notice.profile.why.gpuProbeFailedLinux": "原因：無法檢查顯示卡（nvidia-smi 沒有回應，也沒有找到 AMD 顯示卡），所以不使用 GPU 版的執行檔。",
  "notice.run.gpuUnchecked": "無法檢查顯示卡（nvidia-smi 沒有回應），所以這部影片改用 CPU 處理，速度會慢很多。如果想再試一次顯示卡，請取消這部影片後重新開始。",
  "notice.run.gpuUncheckedLinux": "無法檢查顯示卡（nvidia-smi 沒有回應，也沒有找到 AMD 顯示卡），所以這部影片改用 CPU 處理，速度會慢很多。如果想再試一次顯示卡，請取消這部影片後重新開始。",
  "notice.switch.gpuUnchecked": "無法檢查顯示卡，因此不知道這台電腦是否有「{profile}」需要的 {need} MiB 顯示記憶體。如果 GPU 跑不動，自檢會改用 CPU。",
  "hw.gpuUnchecked": "無法檢查顯示卡",
  "summary.make": "製作重點摘要",
  "app.summaryBlocked": "這部影片正在處理中，等它完成後才能製作重點摘要",
  "app.summaryFailed": "無法製作重點摘要：{reason}",
  "progress.summaryOnly": "只會製作重點摘要，字幕和翻譯不會重做。",
  "player.lib.unfinished": "未完成的影片",
  "player.lib.stoppedStep": "停在：{step}",
  "player.lib.resume": "繼續處理",
  "batch.state.noSummary": "字幕完成，沒有摘要",
  "summary.failed": "重點摘要製作失敗，字幕不受影響。",
  "app.summaryNotMade": "字幕已完成，但重點摘要製作失敗。可以到「摘要」分頁製作。",
} satisfies Record<keyof typeof en, string>;
