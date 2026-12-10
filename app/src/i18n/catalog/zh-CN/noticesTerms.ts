// Machine translation. No native speaker has read it.
import type { noticesTerms as en } from "../en/noticesTerms";

export const noticesTerms = {
  "notice.terms.noneOn": "这个视频没有启用任何专有名词表：请先在“专有名词表”里启用至少一个",
  "notice.terms.noneForLanguage": "启用的专有名词表没有{lang}的译名，无法用来修正",
  "notice.terms.invalid": "这个专有名词表无法使用：{reason}",
  "notice.terms.unreadable": "无法读取专有名词表文件：{error}",
  "notice.terms.unknownList": "找不到专有名词表 {id}",
  "notice.terms.noReport": "没有需要检查的{lang}专有名词修正",
} satisfies Record<keyof typeof en, string>;
