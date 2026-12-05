// Machine translation (Taiwan source to mainland terms). No native speaker has read it.
import type { errors as en } from "../en/errors";

export const errors = {
  "errors.jobRunning": "这部视频正在处理中，请等它完成后再试。",
  "errors.backendLost": "与后台服务的连接中断，这次处理停止了。软件会自行重新启动后台服务，不需要重启本软件。已完成的步骤会保留，从下方列表再次选择这个视频即可继续。",
  "errors.updateUnreadable": "更新检查返回了无法识别的结果。",
  "errors.updateIncomplete": "更新没有完成。",
} satisfies Record<keyof typeof en, string>;
