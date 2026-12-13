/** How long the "from here" burned clip is. */
export const CLIP_S = 30;
/** The shortest part the backend burns (`MIN_PART_S` in `backend/core/render.py`). */
const MIN_PART_S = 1;

/**
 * The part the 30 s clip burns: `CLIP_S` from `atS`, or what is left of the video when that is
 * shorter. When under `MIN_PART_S` is left, which the backend refuses, the clip is the last
 * `CLIP_S` instead, so a press near the end still makes a clip. `durationS` is 0 when unknown.
 */
export function clipSpan(atS: number, durationS: number): { readonly startS: number; readonly endS: number } {
  if (!(durationS > 0)) return { startS: atS, endS: atS + CLIP_S };
  if (durationS - atS < MIN_PART_S) return { startS: Math.max(0, durationS - CLIP_S), endS: durationS };
  return { startS: atS, endS: Math.min(atS + CLIP_S, durationS) };
}
