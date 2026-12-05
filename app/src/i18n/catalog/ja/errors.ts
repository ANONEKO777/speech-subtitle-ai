// Machine translation. No native speaker has read it.
import type { errors as en } from "../en/errors";

export const errors = {
  "errors.jobRunning": "この動画は処理中です。完了してからもう一度お試しください。",
  "errors.backendLost": "バックグラウンドサービスとの接続が切れたため、この処理は停止しました。サービスはアプリが自動で起動し直すので、アプリを再起動する必要はありません。完了した工程は残ります。下の一覧からこの動画を選ぶと、続きから処理できます。",
  "errors.updateUnreadable": "更新の確認結果を読み取れませんでした。",
  "errors.updateIncomplete": "更新は完了しませんでした。",
} satisfies Record<keyof typeof en, string>;
