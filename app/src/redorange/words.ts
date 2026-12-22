import type { Translate } from "../i18n";
import { type TimeRange, clock } from "../rangeburn/timeline";

/** How long a stretch lasts, in words: "45 s", "1 min 32 s", "2 min". */
export function lengthWords(ms: number, t: Translate): string {
  const seconds = Math.round(ms / 1000);
  const m = Math.floor(seconds / 60);
  if (m === 0) return t("redoRange.seconds", { s: seconds });
  return seconds % 60 === 0 ? t("redoRange.wholeMinutes", { m }) : t("redoRange.minutes", { m, s: seconds % 60 });
}

/** The line that names a stretch without subtitles, the same in the subtitle list and in the dialog. */
export function holeWords(hole: TimeRange, durationMs: number, t: Translate): string {
  const hours = durationMs >= 3_600_000;
  return t("redoRange.hole", { start: clock(hole.startMs, 0, hours), end: clock(hole.endMs, 0, hours), length: lengthWords(hole.endMs - hole.startMs, t) });
}
