// Machine translation. No native speaker has read it.
import type { robustness as en } from "../en/robustness";

export const robustness = {
  "notice.service.diskFull": "ディスクの空き容量が足りないため、この操作は完了しませんでした。空き容量を増やしてから、もう一度お試しください。（{error}）",
  "notice.service.operationFailed": "このパソコンでファイルまたはシステムの操作を実行できなかったため、この操作は完了しませんでした：{error}",
} satisfies Record<keyof typeof en, string>;
