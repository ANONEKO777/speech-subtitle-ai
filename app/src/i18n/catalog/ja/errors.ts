// Machine translation. No native speaker has read it.
import type { errors as en } from "../en/errors";

export const errors = {
  "errors.jobRunning": "この動画は処理中です。完了してからもう一度お試しください。",
  "errors.backendLost": "バックグラウンドサービスとの接続が切れたため、この処理は停止しました。サービスはアプリが自動で起動し直すので、アプリを再起動する必要はありません。完了した工程は残ります。下の一覧からこの動画を選ぶと、続きから処理できます。",
  "errors.updateUnreadable": "更新の確認結果を読み取れませんでした。",
  "errors.updateIncomplete": "更新は完了しませんでした。",
  "errors.fileUnopenable": "このファイルを開けませんでした：{file}。ファイルが元の場所にあるか、読み取る権限があるかを確認してください。",
  "errors.mediaUnreadable": "{file} を動画または音声ファイルとして読み込めませんでした。ファイルが壊れているか不完全であるか、動画ではない可能性があります。",
  "errors.audioUnextracted": "{file} から音声を取り出せませんでした。ファイルが壊れているか、メモリやディスクの空き容量が足りない可能性があります。",
  "errors.componentsMissing": "必要なコンポーネントがインストールされていません。不足しているか、ダウンロード中の可能性があります。「設定」を開いて確認し、ダウンロードしてください。",
  "errors.componentsDamaged": "必要なコンポーネントが壊れていて、読み込めませんでした。「設定」を開いて、そのコンポーネントの「修復」か「再ダウンロード」を実行してください。",
  "errors.noSound": "{file} には音声がないため、字幕を作れません。音声のある動画か音声ファイルを選んでください。",
  "errors.hostUnreachable": "{host} に接続できません",
  "errors.details": "技術的な詳細",
  "errors.openSettings": "設定を開く",
  "errors.windowFailed": "この画面で問題が発生しました。完了した作業は保存されています。ウィンドウを再読み込みすると続けられます。",
  "errors.reload": "再読み込み",
} satisfies Record<keyof typeof en, string>;
