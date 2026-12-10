// Machine translation. No native speaker has read it.
import type { retranslate as en } from "../en/retranslate";

export const retranslate = {
  "retranslate.line": "モデルで再翻訳",
  "retranslate.lineTitle": "この字幕をモデルにもう一度翻訳させます。Ctrl+Z で元に戻せます",
  "retranslate.row": "この字幕を再翻訳",
  "retranslate.failedAll": "すべて再翻訳",
  "retranslate.failedAllTitle": "この言語で翻訳に失敗した字幕を、すべてモデルにもう一度翻訳させます",
  "retranslate.title": "再翻訳",
  "retranslate.starting": "モデルを起動しています…",
  "retranslate.waiting": "ほかの処理が終わるのを待っています…",
  "retranslate.progress": "再翻訳中：{done}／{total} 件完了",
  "retranslate.cancelling": "キャンセルしています…",
  "retranslate.cancel": "キャンセル",
  "retranslate.changed.one": "{n} 件を再翻訳しました",
  "retranslate.changed.other": "{n} 件を再翻訳しました",
  "retranslate.same.one": "{n} 件はモデルの翻訳が元と同じでした",
  "retranslate.same.other": "{n} 件はモデルの翻訳が元と同じでした",
  "retranslate.kept.one": "{n} 件はモデルの回答がチェックに通らなかったため、元のままです",
  "retranslate.kept.other": "{n} 件はモデルの回答がチェックに通らなかったため、元のままです",
  "retranslate.done": "{said}。",
  "retranslate.doneUndo": "{said}。Ctrl+Z で元に戻せます。",
  "retranslate.cancelled": "再翻訳をキャンセルしました。字幕は変わっていません。",
  "retranslate.failed": "再翻訳できませんでした：{reason}",
  "retranslate.lost": "バックグラウンドサービスとの接続が切れたため、どの字幕が変わったか分かりません。動画を開き直して確認してください。",
  "retranslate.busy": "字幕を再翻訳しています。終わってから編集できます。",
} satisfies Record<keyof typeof en, string>;
