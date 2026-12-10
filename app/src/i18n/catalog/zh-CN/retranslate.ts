// Machine translation (Taiwan source to mainland terms). No native speaker has read it.
import type { retranslate as en } from "../en/retranslate";

export const retranslate = {
  "retranslate.line": "请模型重新翻译",
  "retranslate.lineTitle": "请模型重新翻译这一句，可以按 Ctrl+Z 撤销",
  "retranslate.row": "重新翻译这一句",
  "retranslate.failedAll": "全部重新翻译",
  "retranslate.failedAllTitle": "请模型把这个语言翻译失败的字幕全部重新翻译",
  "retranslate.title": "重新翻译",
  "retranslate.starting": "正在启动模型…",
  "retranslate.waiting": "等待其他任务完成…",
  "retranslate.progress": "正在重新翻译：已完成 {done}/{total} 条",
  "retranslate.cancelling": "正在取消…",
  "retranslate.cancel": "取消",
  "retranslate.changed.one": "{n} 条已重新翻译",
  "retranslate.changed.other": "{n} 条已重新翻译",
  "retranslate.same.one": "{n} 条模型给出的译文和原来相同",
  "retranslate.same.other": "{n} 条模型给出的译文和原来相同",
  "retranslate.kept.one": "{n} 条模型的回答没有通过检查，保持原样",
  "retranslate.kept.other": "{n} 条模型的回答没有通过检查，保持原样",
  "retranslate.done": "{said}。",
  "retranslate.doneUndo": "{said}。按 Ctrl+Z 可以撤销。",
  "retranslate.cancelled": "已取消重新翻译，字幕没有改变。",
  "retranslate.failed": "无法重新翻译：{reason}",
  "retranslate.lost": "和后台服务的连接中断了，不确定哪些字幕已经改变。请重新打开这个视频查看。",
  "retranslate.busy": "正在重新翻译字幕，完成后才能编辑。",
} satisfies Record<keyof typeof en, string>;
