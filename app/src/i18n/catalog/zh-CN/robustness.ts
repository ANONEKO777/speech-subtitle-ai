// Machine translation (Taiwan source to mainland terms). No native speaker has read it.
import type { robustness as en } from "../en/robustness";

export const robustness = {
  "notice.service.diskFull": "磁盘空间不足，这个操作没有完成。请清理出一些磁盘空间后再试一次。（{error}）",
  "notice.service.operationFailed": "这台电脑无法完成某项文件或系统操作，这个操作没有完成：{error}",
} satisfies Record<keyof typeof en, string>;
