// Machine translation (Taiwan source to mainland terms). No native speaker has read it.
import type { errors as en } from "../en/errors";

export const errors = {
  "errors.jobRunning": "这个视频正在处理中，请等它完成后再试。",
  "errors.backendLost": "与后台服务的连接中断，这次处理停止了。软件会自行重新启动后台服务，不需要重启本软件。已完成的步骤会保留，从下方列表再次选择这个视频即可继续。",
  "errors.updateUnreadable": "更新检查返回了无法识别的结果。",
  "errors.updateIncomplete": "更新未完成。",
  "errors.fileUnopenable": "无法打开这个文件：{file}。请确认文件还在原来的位置，并且你有读取它的权限。",
  "errors.mediaUnreadable": "无法将 {file} 作为视频或音频文件读取。文件可能已损坏或不完整，或者根本不是视频。",
  "errors.audioUnextracted": "无法从 {file} 提取声音。文件可能已损坏，或者电脑的内存或磁盘空间不足。",
  "errors.componentsMissing": "所需组件尚未安装，可能缺失或仍在下载中。请打开“设置”查看并下载。",
  "errors.componentsDamaged": "所需组件已损坏，无法加载。请打开“设置”，对该组件使用“修复”或“重新下载”。",
  "errors.noSound": "{file} 里没有声音，所以无法生成字幕。请换用有声音的视频或音频文件。",
  "errors.hostUnreachable": "无法连接 {host}",
  "errors.details": "技术详情",
  "errors.openSettings": "打开设置",
  "errors.windowFailed": "这个界面出了问题。已完成的结果都已保存，重新加载窗口即可继续。",
  "errors.reload": "重新加载",
} satisfies Record<keyof typeof en, string>;
