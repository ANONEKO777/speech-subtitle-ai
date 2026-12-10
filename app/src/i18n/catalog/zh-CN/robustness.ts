// Machine translation (Taiwan source to mainland terms). No native speaker has read it.
import type { robustness as en } from "../en/robustness";

export const robustness = {
  "notice.service.diskFull": "磁盘空间不足，这个操作没有完成。请清理出一些磁盘空间后再试一次。（{error}）",
  "notice.service.operationFailed": "这台电脑无法完成某项文件或系统操作，这个操作没有完成：{error}",
  "notice.profile.why.gpuProbeFailed": "原因：无法检查显卡（nvidia-smi 没有响应），所以不使用 GPU 版可执行文件。",
  "notice.profile.why.gpuProbeFailedLinux": "原因：无法检查显卡（nvidia-smi 没有响应，也没有找到 AMD 显卡），所以不使用 GPU 版可执行文件。",
  "notice.run.gpuUnchecked": "无法检查显卡（nvidia-smi 没有响应），所以这个视频改用 CPU 处理，速度会慢很多。如果想再试一次显卡，请取消这个视频后重新开始。",
  "notice.run.gpuUncheckedLinux": "无法检查显卡（nvidia-smi 没有响应，也没有找到 AMD 显卡），所以这个视频改用 CPU 处理，速度会慢很多。如果想再试一次显卡，请取消这个视频后重新开始。",
  "notice.switch.gpuUnchecked": "无法检查显卡，因此不知道这台电脑是否有“{profile}”需要的 {need} MiB 显存。如果 GPU 跑不动，自检会改用 CPU。",
  "hw.gpuUnchecked": "无法检查显卡",
  "summary.make": "生成重点摘要",
  "app.summaryBlocked": "这个视频正在处理中，等它完成后才能生成重点摘要",
  "app.summaryFailed": "无法生成重点摘要：{reason}",
  "progress.summaryOnly": "只会生成重点摘要，字幕和翻译不会重做。",
  "player.lib.unfinished": "未完成的视频",
  "player.lib.stoppedStep": "停在：{step}",
  "player.lib.resume": "继续处理",
  "batch.state.noSummary": "字幕完成，没有摘要",
  "summary.failed": "重点摘要生成失败，字幕不受影响。",
  "app.summaryNotMade": "字幕已完成，但重点摘要生成失败。可以到“摘要”标签页生成。",
} satisfies Record<keyof typeof en, string>;
