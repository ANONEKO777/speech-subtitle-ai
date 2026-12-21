import type { TimeRange } from "../rangeburn/timeline";

/** A stretch with no subtitle this long or longer is offered as a part to recognize again. */
export const HOLE_MS = 20_000;

/**
 * The stretches of the video with no cue that last at least `minMs`, in time order: between two
 * cues, before the first and after the last up to `durationMs`. Cues may come in any order and may
 * overlap. Times are those of the cues, which are the times of the audio.
 */
export function findHoles(cues: readonly TimeRange[], durationMs: number, minMs = HOLE_MS): TimeRange[] {
  const sorted = [...cues].sort((a, b) => a.startMs - b.startMs);
  const holes: TimeRange[] = [];
  let covered = 0;
  for (const cue of sorted) {
    const startMs = Math.min(cue.startMs, durationMs);
    if (startMs - covered >= minMs) holes.push({ startMs: covered, endMs: startMs });
    covered = Math.max(covered, Math.min(cue.endMs, durationMs));
  }
  if (durationMs - covered >= minMs) holes.push({ startMs: covered, endMs: durationMs });
  return holes;
}

/** The hole that holds `ms`, or null. */
export const holeAt = (holes: readonly TimeRange[], ms: number): TimeRange | null => holes.find((h) => ms >= h.startMs && ms < h.endMs) ?? null;
