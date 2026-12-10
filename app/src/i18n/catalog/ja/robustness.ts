// Machine translation. No native speaker has read it.
import type { robustness as en } from "../en/robustness";

export const robustness = {
  "notice.service.diskFull": "ディスクの空き容量が足りないため、この操作は完了しませんでした。空き容量を増やしてから、もう一度お試しください。（{error}）",
  "notice.service.operationFailed": "このパソコンでファイルまたはシステムの操作を実行できなかったため、この操作は完了しませんでした：{error}",
  "notice.profile.why.gpuProbeFailed": "理由：グラフィックスカードを確認できなかったため（nvidia-smi が応答しません）、GPU 版の実行ファイルは使いません。",
  "notice.profile.why.gpuProbeFailedLinux": "理由：グラフィックスカードを確認できなかったため（nvidia-smi が応答せず、AMD のカードも見つかりません）、GPU 版の実行ファイルは使いません。",
  "notice.run.gpuUnchecked": "グラフィックスカードを確認できなかったため（nvidia-smi が応答しません）、この動画は CPU で処理します。かなり時間がかかります。グラフィックスカードをもう一度試すには、この動画の処理をキャンセルして、最初から開始してください。",
  "notice.run.gpuUncheckedLinux": "グラフィックスカードを確認できなかったため（nvidia-smi が応答せず、AMD のカードも見つかりません）、この動画は CPU で処理します。かなり時間がかかります。グラフィックスカードをもう一度試すには、この動画の処理をキャンセルして、最初から開始してください。",
  "notice.switch.gpuUnchecked": "グラフィックスカードを確認できなかったため、このコンピューターに「{profile}」に必要な {need} MiB の VRAM があるかは分かりません。GPU で実行できない場合、セルフテストは CPU に切り替えます。",
  "hw.gpuUnchecked": "グラフィックスカードを確認できませんでした",
  "summary.make": "要約を作成",
  "app.summaryBlocked": "この動画は処理中です。完了すると要約を作成できます",
  "app.summaryFailed": "要約を作成できませんでした：{reason}",
  "progress.summaryOnly": "要約だけを作成します。字幕と翻訳はやり直しません。",
  "player.lib.unfinished": "未完了の動画",
  "player.lib.stoppedStep": "中断した工程：{step}",
  "player.lib.resume": "処理を再開",
  "batch.state.noSummary": "字幕は完成、要約なし",
  "summary.failed": "要約を作成できませんでした。字幕には影響ありません。",
  "app.summaryNotMade": "字幕は完成しましたが、要約を作成できませんでした。「要約」タブで作成できます。",
} satisfies Record<keyof typeof en, string>;
