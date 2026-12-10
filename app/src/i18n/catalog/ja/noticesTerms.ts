// Machine translation. No native speaker has read it.
import type { noticesTerms as en } from "../en/noticesTerms";

export const noticesTerms = {
  "notice.terms.noneOn": "この動画で有効な用語リストがありません。先に「用語リスト」でリストを有効にしてください",
  "notice.terms.noneForLanguage": "有効な用語リストに{lang}の訳語がないため、修正できません",
  "notice.terms.invalid": "この用語リストは使用できません：{reason}",
  "notice.terms.unreadable": "用語リストのファイルを読み込めません：{error}",
  "notice.terms.unknownList": "用語リスト {id} が見つかりません",
  "notice.terms.noReport": "確認する{lang}の用語修正はありません",
} satisfies Record<keyof typeof en, string>;
