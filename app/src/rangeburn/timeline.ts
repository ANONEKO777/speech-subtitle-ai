/**
 * The model of the range picker's timeline, apart from React and the canvas: the part of the video
 * chosen, the window of time on screen (zoom as pixels per second, scroll as the time at the left
 * edge), ruler ticks, snapping, and what a drag does. Times are milliseconds of the video.
 */

/** A part of the video, from `startMs` up to `endMs`. */
export interface TimeRange {
  readonly startMs: number;
  readonly endMs: number;
}

/** The video the timeline shows. `frameMs` is the length of one frame. */
export interface Media {
  readonly durationMs: number;
  readonly frameMs: number;
}

/** The window of time on screen: `pxPerSec` is the zoom and `leftMs` the time at the left edge. */
export interface View {
  readonly pxPerSec: number;
  readonly leftMs: number;
  readonly widthPx: number;
}

/** The shortest part the backend burns (`MIN_PART_S` in `backend/core/render.py`). */
export const MIN_RANGE_MS = 1000;
/** How long the part is when the picker opens, from the player's position. */
export const FIRST_RANGE_MS = 30_000;
/** At the deepest zoom one frame is this wide. */
const PX_PER_FRAME = 12;
/** A drag within this many pixels of a target lands on it. */
export const SNAP_PX = 8;
/** A press on the track that moves less than this is a click, which moves the playhead. */
export const CLICK_PX = 3;

const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);

export const visibleMs = (v: View) => (v.widthPx / v.pxPerSec) * 1000;
export const msAt = (v: View, px: number) => v.leftMs + (px / v.pxPerSec) * 1000;
export const pxAt = (v: View, ms: number) => ((ms - v.leftMs) * v.pxPerSec) / 1000;

/** The widest and the deepest zoom: the whole video across the width, and a frame `PX_PER_FRAME` wide. */
export function zoomLimits(media: Media, widthPx: number): { readonly min: number; readonly max: number } {
  const min = widthPx / Math.max(media.durationMs / 1000, 0.001);
  return { min, max: Math.max(min, (PX_PER_FRAME * 1000) / media.frameMs) };
}

/** `v` with its zoom inside the limits and its window inside the video. */
export function clampView(v: View, media: Media): View {
  const { min, max } = zoomLimits(media, v.widthPx);
  const pxPerSec = clamp(v.pxPerSec, min, max);
  const span = (v.widthPx / pxPerSec) * 1000;
  return { pxPerSec, widthPx: v.widthPx, leftMs: clamp(v.leftMs, 0, Math.max(0, media.durationMs - span)) };
}

export const fitView = (media: Media, widthPx: number): View => clampView({ pxPerSec: 0, leftMs: 0, widthPx }, media);

/** `v` at the zoom `pxPerSec`, keeping the time under `anchorPx` where it is. */
export function zoomTo(v: View, media: Media, pxPerSec: number, anchorPx: number): View {
  const anchorMs = msAt(v, anchorPx);
  const { min, max } = zoomLimits(media, v.widthPx);
  const next = clamp(pxPerSec, min, max);
  return clampView({ ...v, pxPerSec: next, leftMs: anchorMs - (anchorPx / next) * 1000 }, media);
}

export const zoomBy = (v: View, media: Media, factor: number, anchorPx: number) => zoomTo(v, media, v.pxPerSec * factor, anchorPx);

export const panBy = (v: View, media: Media, dxPx: number) => clampView({ ...v, leftMs: v.leftMs + (dxPx / v.pxPerSec) * 1000 }, media);

/** Centres `ms` on screen. */
export const centreOn = (v: View, media: Media, ms: number) => clampView({ ...v, leftMs: ms - visibleMs(v) / 2 }, media);

/** The zoom at which `range` fills `share` of the width, centred. */
export function zoomToRange(v: View, media: Media, range: TimeRange, share = 0.8): View {
  const pxPerSec = (v.widthPx * share) / Math.max((range.endMs - range.startMs) / 1000, 0.001);
  return centreOn(zoomTo(v, media, pxPerSec, 0), media, (range.startMs + range.endMs) / 2);
}

/** Scrolls so `ms` is on screen, a page at a time, the way an editor follows its playhead. */
export function reveal(v: View, media: Media, ms: number): View {
  const span = visibleMs(v);
  if (ms >= v.leftMs && ms <= v.leftMs + span) return v;
  return clampView({ ...v, leftMs: ms - span * 0.1 }, media);
}

/**
 * Scrolls by the least that brings `ms` back inside the window, `marginPx` from the edge it left
 * by: a key that moves the playhead past the edge shows it just inside, and a jump shows it at the near side.
 */
export function keepInView(v: View, media: Media, ms: number, marginPx = 24): View {
  const marginMs = (Math.min(marginPx, v.widthPx / 4) / v.pxPerSec) * 1000;
  const span = visibleMs(v);
  if (ms < v.leftMs + marginMs) return clampView({ ...v, leftMs: ms - marginMs }, media);
  if (ms > v.leftMs + span - marginMs) return clampView({ ...v, leftMs: ms + marginMs - span }, media);
  return v;
}

/** The narrowest a line's block is drawn, so a line stays visible when the whole video is on screen. */
export const MIN_BLOCK_PX = 3;

/** Where a line's block goes on the track: its left edge and its width, at least `MIN_BLOCK_PX`. */
export function cueBlock(v: View, startMs: number, endMs: number): { readonly x: number; readonly w: number } {
  const x = pxAt(v, startMs);
  return { x, w: Math.max(MIN_BLOCK_PX, pxAt(v, endMs) - x) };
}

/** Where the zoom is between its limits, 0 (whole video) to 1 (deepest), on a log scale for a slider. */
export function zoomShare(v: View, media: Media): number {
  const { min, max } = zoomLimits(media, v.widthPx);
  return max <= min ? 0 : Math.log(v.pxPerSec / min) / Math.log(max / min);
}

export function zoomFromShare(v: View, media: Media, share: number): View {
  const { min, max } = zoomLimits(media, v.widthPx);
  return zoomTo(v, media, min * (max / min) ** clamp(share, 0, 1), v.widthPx / 2);
}

const TICK_STEPS_MS = [
  1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10_000, 15_000, 30_000, 60_000, 120_000, 300_000, 600_000, 900_000,
  1_800_000, 3_600_000, 7_200_000,
];

/** The ruler: labelled ticks at least `labelPx` apart, five unlabelled ones between each, and how many decimals a label needs. */
export interface Ticks {
  readonly stepMs: number;
  readonly major: readonly number[];
  readonly minor: readonly number[];
  readonly decimals: 0 | 1 | 2 | 3;
}

export function ticks(v: View, media: Media, labelPx = 84): Ticks {
  const stepMs = TICK_STEPS_MS.find((step) => (step * v.pxPerSec) / 1000 >= labelPx) ?? TICK_STEPS_MS.at(-1) ?? 1000;
  const minorMs = stepMs / (String(stepMs).startsWith("2") ? 4 : 5);
  const end = Math.min(media.durationMs, v.leftMs + visibleMs(v));
  const major: number[] = [];
  const minor: number[] = [];
  for (let at = Math.floor(v.leftMs / minorMs) * minorMs; at <= end; at += minorMs) {
    const ms = Math.round(at * 1000) / 1000;
    if (ms < v.leftMs) continue;
    if (Math.abs(ms / stepMs - Math.round(ms / stepMs)) < 1e-6) major.push(ms);
    else minor.push(ms);
  }
  const decimals = stepMs >= 1000 ? 0 : stepMs >= 100 ? 1 : stepMs >= 10 ? 2 : 3;
  return { stepMs, major, minor, decimals };
}

/** `ms` as `m:ss`, `h:mm:ss`, or with `decimals` digits after the seconds. Hours show when `hours` is set. */
export function clock(ms: number, decimals: 0 | 1 | 2 | 3 = 3, hours = false): string {
  const unit = 10 ** (3 - decimals);
  const whole = Math.round(Math.max(0, ms) / unit) * unit;
  const h = Math.floor(whole / 3_600_000);
  const m = Math.floor(whole / 60_000) % 60;
  const s = Math.floor(whole / 1000) % 60;
  const fraction = decimals ? `.${String(whole % 1000).padStart(3, "0").slice(0, decimals)}` : "";
  const ss = `${String(s).padStart(2, "0")}${fraction}`;
  return hours || h > 0 ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

/** The milliseconds of a time typed as `s`, `m:ss` or `h:mm:ss`, each with an optional `.mmm` (or `,mmm`); null when it is not one. */
export function parseClock(text: string): number | null {
  const match = /^\s*(?:(?:(\d+):)?(\d+):)?(\d+)(?:[.,](\d{1,3}))?\s*$/.exec(text);
  if (!match) return null;
  const [, h, m, s, fraction] = match;
  if ((h !== undefined || m !== undefined) && Number(s) > 59) return null;
  if (h !== undefined && Number(m) > 59) return null;
  return (Number(h ?? 0) * 3600 + Number(m ?? 0) * 60 + Number(s)) * 1000 + Number((fraction ?? "").padEnd(3, "0"));
}

/** Why a range cannot be burned, or null when it can. */
export type RangeProblem = { readonly kind: "order" } | { readonly kind: "short" } | { readonly kind: "past"; readonly durationMs: number };

export function rangeProblem(range: TimeRange, media: Media): RangeProblem | null {
  if (range.endMs <= range.startMs) return { kind: "order" };
  if (range.endMs > media.durationMs || range.startMs < 0) return { kind: "past", durationMs: media.durationMs };
  if (range.endMs - range.startMs < MIN_RANGE_MS) return { kind: "short" };
  return null;
}

/** The part the picker opens with: `FIRST_RANGE_MS` from the player's position, moved back when the video ends sooner. */
export function firstRange(positionMs: number, media: Media): TimeRange {
  const length = Math.min(FIRST_RANGE_MS, media.durationMs);
  const startMs = clamp(Math.round(positionMs), 0, Math.max(0, media.durationMs - length));
  return { startMs, endMs: startMs + length };
}

/** `range` with one edge at `ms`, kept inside the video and at least `MIN_RANGE_MS` from the other edge. */
export function setEdge(range: TimeRange, edge: "in" | "out", ms: number, media: Media): TimeRange {
  if (edge === "in") return { ...range, startMs: clamp(Math.round(ms), 0, Math.max(0, range.endMs - MIN_RANGE_MS)) };
  return { ...range, endMs: clamp(Math.round(ms), Math.min(media.durationMs, range.startMs + MIN_RANGE_MS), media.durationMs) };
}

/**
 * `range` with the start (`in`) or the end (`out`) marked at `ms`, the way an editor's I and O keys
 * do. A start marked past the end, or an end before the start, takes the range along with its length.
 */
export function mark(range: TimeRange, edge: "in" | "out", ms: number, media: Media): TimeRange {
  const length = range.endMs - range.startMs;
  const at = clamp(Math.round(ms), 0, media.durationMs);
  if (edge === "in") {
    if (at <= range.endMs - MIN_RANGE_MS) return setEdge(range, "in", at, media);
    const endMs = Math.min(media.durationMs, at + length);
    return { startMs: Math.max(0, Math.min(at, endMs - MIN_RANGE_MS)), endMs };
  }
  if (at >= range.startMs + MIN_RANGE_MS) return setEdge(range, "out", at, media);
  const startMs = Math.max(0, at - length);
  return { startMs, endMs: Math.min(media.durationMs, Math.max(at, startMs + MIN_RANGE_MS)) };
}

/** `range` moved by `deltaMs` with its length kept, stopping at either end of the video. */
export function moveRange(range: TimeRange, deltaMs: number, media: Media): TimeRange {
  const length = range.endMs - range.startMs;
  const startMs = clamp(Math.round(range.startMs + deltaMs), 0, Math.max(0, media.durationMs - length));
  return { startMs, endMs: startMs + length };
}

/** The range between two times in either order, lengthened to `MIN_RANGE_MS` away from `anchorMs`. */
export function spanBetween(anchorMs: number, ms: number, media: Media): TimeRange {
  const a = clamp(Math.round(anchorMs), 0, media.durationMs);
  const b = clamp(Math.round(ms), 0, media.durationMs);
  if (Math.abs(b - a) >= MIN_RANGE_MS) return { startMs: Math.min(a, b), endMs: Math.max(a, b) };
  if (b >= a) return a + MIN_RANGE_MS <= media.durationMs ? { startMs: a, endMs: a + MIN_RANGE_MS } : { startMs: Math.max(0, a - MIN_RANGE_MS), endMs: a };
  return a - MIN_RANGE_MS >= 0 ? { startMs: a - MIN_RANGE_MS, endMs: a } : { startMs: a, endMs: Math.min(media.durationMs, a + MIN_RANGE_MS) };
}

/** Where an edge may snap: the start and the end of every cue as shown on the video, and both ends of the video. Sorted. */
export function snapTargets(cues: readonly TimeRange[], offsetMs: number, media: Media): number[] {
  const found = [0, media.durationMs];
  for (const c of cues) found.push(c.startMs + offsetMs, c.endMs + offsetMs);
  return found.filter((ms) => ms >= 0 && ms <= media.durationMs).sort((a, b) => a - b);
}

/** The target of the sorted `targets` (and `extra`, such as the playhead) closest to `ms`, when it is within `withinMs`. */
export function snapTo(ms: number, targets: readonly number[], withinMs: number, extra: readonly number[] = []): number | null {
  let lo = 0;
  let hi = targets.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if ((targets[mid] ?? 0) < ms) lo = mid + 1;
    else hi = mid;
  }
  let best: number | null = null;
  for (const at of [targets[lo - 1], targets[lo], ...extra]) {
    if (at === undefined) continue;
    if (Math.abs(at - ms) <= withinMs && (best === null || Math.abs(at - ms) < Math.abs(best - ms))) best = at;
  }
  return best;
}

/** What a press on the timeline grabbed. */
export type Hit = "in" | "out" | "body" | "track" | "ruler";

/** The part of the timeline under `px`: a range edge within `edgePx`, the range, the empty track, or the ruler above it. */
export function hitTest(v: View, range: TimeRange, px: number, onRuler: boolean, edgePx = 7): Hit {
  if (onRuler) return "ruler";
  const inPx = pxAt(v, range.startMs);
  const outPx = pxAt(v, range.endMs);
  const toIn = Math.abs(px - inPx);
  const toOut = Math.abs(px - outPx);
  if (Math.min(toIn, toOut) <= edgePx) return toIn < toOut || (toIn === toOut && px < inPx) ? "in" : "out";
  return px > inPx && px < outPx ? "body" : "track";
}

/** A drag under way. `grabPx` is where it began, so a press that does not move stays a click. */
export type Drag =
  | { readonly kind: "in" | "out" }
  | { readonly kind: "move"; readonly grabMs: number; readonly grabPx: number; readonly from: TimeRange }
  | { readonly kind: "create"; readonly anchorMs: number; readonly grabPx: number }
  | { readonly kind: "scrub" }
  | { readonly kind: "pan"; readonly grabPx: number; readonly from: View };

export function beginDrag(hit: Hit, v: View, range: TimeRange, px: number, pan: boolean): Drag {
  if (pan) return { kind: "pan", grabPx: px, from: v };
  switch (hit) {
    case "in":
    case "out":
      return { kind: hit };
    case "body":
      return { kind: "move", grabMs: msAt(v, px), grabPx: px, from: range };
    case "track":
      return { kind: "create", anchorMs: msAt(v, px), grabPx: px };
    case "ruler":
      return { kind: "scrub" };
  }
}

/** What the timeline shows after a drag step: the range, the view, the playhead (null keeps it) and the snap guide. */
export interface Dragged {
  readonly range: TimeRange;
  readonly view: View;
  readonly playheadMs: number | null;
  readonly guideMs: number | null;
}

export interface DragContext {
  readonly range: TimeRange;
  readonly view: View;
  readonly media: Media;
  /** Sorted snap targets, or null when snapping is off for this step. */
  readonly targets: readonly number[] | null;
  readonly playheadMs: number;
}

/** One step of `drag` with the pointer at `px`. */
export function dragTo(drag: Drag, px: number, c: DragContext): Dragged {
  const { view, media } = c;
  const at = clamp(msAt(view, px), 0, media.durationMs);
  const withinMs = (SNAP_PX / view.pxPerSec) * 1000;
  const snapped = (ms: number, playhead = true) => (c.targets ? snapTo(ms, c.targets, withinMs, playhead ? [c.playheadMs] : []) : null);
  const same = { range: c.range, view, playheadMs: null, guideMs: null };
  switch (drag.kind) {
    case "pan":
      return { ...same, view: panBy(drag.from, media, drag.grabPx - px) };
    case "scrub":
      return { ...same, playheadMs: at };
    case "in":
    case "out": {
      const guide = snapped(at);
      const range = setEdge(c.range, drag.kind, guide ?? at, media);
      const edge = drag.kind === "in" ? range.startMs : range.endMs;
      return { ...same, range, guideMs: guide === edge ? guide : null };
    }
    case "move": {
      if (Math.abs(px - drag.grabPx) < CLICK_PX) return same;
      const moved = moveRange(drag.from, at - drag.grabMs, media);
      const toStart = snapped(moved.startMs);
      const toEnd = snapped(moved.endMs);
      const pick =
        toStart !== null && (toEnd === null || Math.abs(toStart - moved.startMs) <= Math.abs(toEnd - moved.endMs))
          ? { guide: toStart, delta: toStart - moved.startMs }
          : toEnd !== null
            ? { guide: toEnd, delta: toEnd - moved.endMs }
            : null;
      const range = pick ? moveRange(moved, pick.delta, media) : moved;
      const landed = pick && (range.startMs === pick.guide || range.endMs === pick.guide);
      return { ...same, range, guideMs: landed ? pick.guide : null };
    }
    case "create": {
      if (Math.abs(px - drag.grabPx) < CLICK_PX) return same;
      const guide = snapped(at);
      return { ...same, range: spanBetween(snapped(drag.anchorMs) ?? drag.anchorMs, guide ?? at, media), guideMs: guide };
    }
  }
}

/** True when a press that ends here never moved far enough to be a drag, so it moves the playhead. */
export const isClick = (drag: Drag, px: number) => (drag.kind === "create" || drag.kind === "move") && Math.abs(px - drag.grabPx) < CLICK_PX;

/** The first cue that ends after `ms`, for drawing only what is on screen. `cues` sorted by start, no overlaps. */
export function firstEndingAfter(cues: readonly TimeRange[], ms: number): number {
  let lo = 0;
  let hi = cues.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if ((cues[mid]?.endMs ?? 0) <= ms) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}
