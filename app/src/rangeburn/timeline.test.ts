import { describe, expect, it } from "vitest";
import {
  type Media,
  type View,
  beginDrag,
  clampView,
  clock,
  cueBlock,
  dragTo,
  firstEndingAfter,
  firstRange,
  fitView,
  hitTest,
  isClick,
  keepInView,
  mark,
  moveRange,
  msAt,
  panBy,
  parseClock,
  pxAt,
  rangeProblem,
  reveal,
  setEdge,
  snapTargets,
  snapTo,
  spanBetween,
  ticks,
  visibleMs,
  zoomBy,
  zoomFromShare,
  zoomLimits,
  zoomShare,
  zoomToRange,
} from "./timeline";

const TWO_HOURS: Media = { durationMs: 7_200_000, frameMs: 40 };
const TEN_MIN: Media = { durationMs: 600_000, frameMs: 1000 / 30 };

describe("the view", () => {
  it("fits the whole video into the width at the widest zoom", () => {
    const v = fitView(TWO_HOURS, 1200);
    expect(v.leftMs).toBe(0);
    expect(visibleMs(v)).toBeCloseTo(7_200_000);
    expect(zoomShare(v, TWO_HOURS)).toBe(0);
  });

  it("zooms around the pointer, so the time under it stays put", () => {
    const v = fitView(TWO_HOURS, 1200);
    const under = msAt(v, 300);
    const zoomed = zoomBy(v, TWO_HOURS, 8, 300);
    expect(zoomed.pxPerSec).toBeCloseTo(v.pxPerSec * 8);
    expect(msAt(zoomed, 300)).toBeCloseTo(under);
  });

  it("stops at the whole video and at a frame twelve pixels wide", () => {
    const v = fitView(TEN_MIN, 1000);
    expect(zoomBy(v, TEN_MIN, 0.1, 500).pxPerSec).toBe(zoomLimits(TEN_MIN, 1000).min);
    const deepest = zoomBy(v, TEN_MIN, 1e9, 500);
    expect((deepest.pxPerSec * TEN_MIN.frameMs) / 1000).toBeCloseTo(12);
    expect(zoomShare(deepest, TEN_MIN)).toBeCloseTo(1);
    expect(zoomFromShare(v, TEN_MIN, 1).pxPerSec).toBeCloseTo(deepest.pxPerSec);
  });

  it("scrolls no further than either end", () => {
    const v = zoomBy(fitView(TEN_MIN, 1000), TEN_MIN, 10, 0);
    expect(panBy(v, TEN_MIN, -5000).leftMs).toBe(0);
    const end = panBy(v, TEN_MIN, 1e9);
    expect(end.leftMs + visibleMs(end)).toBeCloseTo(TEN_MIN.durationMs);
    expect(clampView({ ...v, leftMs: -50 }, TEN_MIN).leftMs).toBe(0);
  });

  it("zooms to a range so it fills most of the width, centred", () => {
    const v = zoomToRange(fitView(TWO_HOURS, 1000), TWO_HOURS, { startMs: 3_600_000, endMs: 3_630_000 });
    expect(pxAt(v, 3_600_000)).toBeCloseTo(100);
    expect(pxAt(v, 3_630_000)).toBeCloseTo(900);
  });

  it("pages to a playhead that left the screen and leaves one that is on it", () => {
    const v = zoomToRange(fitView(TEN_MIN, 1000), TEN_MIN, { startMs: 60_000, endMs: 70_000 });
    expect(reveal(v, TEN_MIN, 65_000)).toBe(v);
    const moved = reveal(v, TEN_MIN, 200_000);
    expect(pxAt(moved, 200_000)).toBeCloseTo(100);
  });

  it("keeps a playhead on screen with the least scrolling plus a margin, whichever side it left", () => {
    const v = zoomToRange(fitView(TEN_MIN, 1000), TEN_MIN, { startMs: 60_000, endMs: 70_000 });
    expect(keepInView(v, TEN_MIN, 65_000, 24)).toBe(v);
    const right = keepInView(v, TEN_MIN, 100_000, 24);
    expect(pxAt(right, 100_000)).toBeCloseTo(1000 - 24);
    const left = keepInView(v, TEN_MIN, 10_000, 24);
    expect(pxAt(left, 10_000)).toBeCloseTo(24);
    expect(keepInView(v, TEN_MIN, 0, 24).leftMs).toBe(0);
    expect(keepInView(v, TEN_MIN, 600_000, 24).leftMs + visibleMs(v)).toBeCloseTo(600_000);
  });

  it("gives a line a visible width at every zoom, and keeps its true width when it is wider", () => {
    const far = fitView(TWO_HOURS, 1000);
    const block = cueBlock(far, 3_600_000, 3_602_000);
    expect(block.w).toBeGreaterThanOrEqual(3);
    expect(block.x).toBeCloseTo(pxAt(far, 3_600_000));
    const near = zoomToRange(far, TWO_HOURS, { startMs: 3_600_000, endMs: 3_610_000 });
    expect(cueBlock(near, 3_600_000, 3_602_000).w).toBeCloseTo(pxAt(near, 3_602_000) - pxAt(near, 3_600_000));
  });
});

describe("the ruler", () => {
  it("puts labels far enough apart and gives them the digits the zoom needs", () => {
    const whole = ticks(fitView(TWO_HOURS, 1200), TWO_HOURS);
    expect(whole.stepMs).toBe(600_000);
    expect(whole.decimals).toBe(0);
    expect(whole.major[0]).toBe(0);
    const deep = zoomBy(fitView(TWO_HOURS, 1200), TWO_HOURS, 1e9, 0);
    const near = ticks(deep, TWO_HOURS);
    expect((near.stepMs * deep.pxPerSec) / 1000).toBeGreaterThanOrEqual(84);
    expect(near.decimals).toBe(1);
    expect(near.minor.length).toBeGreaterThan(near.major.length);
  });

  it("writes times as editors do and reads back what it writes", () => {
    expect(clock(83_456)).toBe("1:23.456");
    expect(clock(3_723_500, 3, true)).toBe("1:02:03.500");
    expect(clock(60_000, 0)).toBe("1:00");
    expect(clock(1_500, 1)).toBe("0:01.5");
    for (const ms of [0, 999, 83_456, 3_723_500, 7_199_960]) expect(parseClock(clock(ms))).toBe(ms);
    expect(parseClock("90")).toBe(90_000);
    expect(parseClock("1:30,5")).toBe(90_500);
    expect(parseClock(" 0:00:01.05 ")).toBe(1050);
    for (const bad of ["", "1:75", "1:61:00", "abc", "1.2.3", "-1", "1:2:3:4"]) expect(parseClock(bad), bad).toBeNull();
  });
});

describe("the range", () => {
  it("opens on thirty seconds from the player, moved back near the end", () => {
    expect(firstRange(83_000, TEN_MIN)).toEqual({ startMs: 83_000, endMs: 113_000 });
    expect(firstRange(590_000, TEN_MIN)).toEqual({ startMs: 570_000, endMs: 600_000 });
    expect(firstRange(0, { durationMs: 12_000, frameMs: 40 })).toEqual({ startMs: 0, endMs: 12_000 });
  });

  it("says what is wrong with a range typed in", () => {
    expect(rangeProblem({ startMs: 5000, endMs: 5000 }, TEN_MIN)).toEqual({ kind: "order" });
    expect(rangeProblem({ startMs: 5000, endMs: 5500 }, TEN_MIN)).toEqual({ kind: "short" });
    expect(rangeProblem({ startMs: 5000, endMs: 700_000 }, TEN_MIN)).toEqual({ kind: "past", durationMs: 600_000 });
    expect(rangeProblem({ startMs: 0, endMs: 600_000 }, TEN_MIN)).toBeNull();
  });

  it("keeps an edge inside the video and a second from the other edge", () => {
    const r = { startMs: 10_000, endMs: 20_000 };
    expect(setEdge(r, "in", 19_800, TEN_MIN)).toEqual({ startMs: 19_000, endMs: 20_000 });
    expect(setEdge(r, "in", -4, TEN_MIN).startMs).toBe(0);
    expect(setEdge(r, "out", 10_200, TEN_MIN)).toEqual({ startMs: 10_000, endMs: 11_000 });
    expect(setEdge(r, "out", 9e9, TEN_MIN).endMs).toBe(600_000);
  });

  it("marks an edge at the playhead and takes the range along when it would cross the other edge", () => {
    const r = { startMs: 10_000, endMs: 20_000 };
    expect(mark(r, "in", 12_000, TEN_MIN)).toEqual({ startMs: 12_000, endMs: 20_000 });
    expect(mark(r, "in", 25_000, TEN_MIN)).toEqual({ startMs: 25_000, endMs: 35_000 });
    expect(mark(r, "in", 599_500, TEN_MIN)).toEqual({ startMs: 599_000, endMs: 600_000 });
    expect(mark(r, "out", 15_000, TEN_MIN)).toEqual({ startMs: 10_000, endMs: 15_000 });
    expect(mark(r, "out", 4000, TEN_MIN)).toEqual({ startMs: 0, endMs: 4000 });
    expect(mark(r, "out", 300, TEN_MIN)).toEqual({ startMs: 0, endMs: 1000 });
  });

  it("moves with its length kept, stopping at either end", () => {
    const r = { startMs: 10_000, endMs: 20_000 };
    expect(moveRange(r, 5000, TEN_MIN)).toEqual({ startMs: 15_000, endMs: 25_000 });
    expect(moveRange(r, -50_000, TEN_MIN)).toEqual({ startMs: 0, endMs: 10_000 });
    expect(moveRange(r, 9e9, TEN_MIN)).toEqual({ startMs: 590_000, endMs: 600_000 });
  });

  it("draws from the press in either direction and is never shorter than a second", () => {
    expect(spanBetween(30_000, 10_000, TEN_MIN)).toEqual({ startMs: 10_000, endMs: 30_000 });
    expect(spanBetween(30_000, 30_200, TEN_MIN)).toEqual({ startMs: 30_000, endMs: 31_000 });
    expect(spanBetween(30_000, 29_900, TEN_MIN)).toEqual({ startMs: 29_000, endMs: 30_000 });
    expect(spanBetween(599_800, 599_900, TEN_MIN)).toEqual({ startMs: 598_800, endMs: 599_800 });
  });
});

const CUES = [
  { startMs: 1000, endMs: 3000 },
  { startMs: 4000, endMs: 6500 },
  { startMs: 9000, endMs: 12_000 },
];

describe("snapping", () => {
  it("lists the edges of every cue on the video, offset included, and the two ends", () => {
    expect(snapTargets(CUES, 500, TEN_MIN)).toEqual([0, 1500, 3500, 4500, 7000, 9500, 12_500, 600_000]);
    expect(snapTargets(CUES, -2000, TEN_MIN)).toEqual([0, 1000, 2000, 4500, 7000, 10_000, 600_000]);
  });

  it("lands on the closest target within reach and on nothing farther", () => {
    const targets = snapTargets(CUES, 0, TEN_MIN);
    expect(snapTo(4100, targets, 200)).toBe(4000);
    expect(snapTo(6400, targets, 200)).toBe(6500);
    expect(snapTo(5000, targets, 200)).toBeNull();
    expect(snapTo(5000, targets, 200, [5150])).toBe(5150);
  });
});

describe("dragging", () => {
  const view: View = { pxPerSec: 100, leftMs: 0, widthPx: 1000 };
  const range = { startMs: 2000, endMs: 5000 };
  const targets = snapTargets(CUES, 0, TEN_MIN);
  const context = { range, view, media: TEN_MIN, targets, playheadMs: 7500 };

  it("tells the edges, the body, the empty track and the ruler apart", () => {
    expect(hitTest(view, range, 203, false)).toBe("in");
    expect(hitTest(view, range, 496, false)).toBe("out");
    expect(hitTest(view, range, 350, false)).toBe("body");
    expect(hitTest(view, range, 700, false)).toBe("track");
    expect(hitTest(view, range, 350, true)).toBe("ruler");
    const thin = { startMs: 2000, endMs: 2050 };
    expect(hitTest(view, thin, 199, false)).toBe("in");
    expect(hitTest(view, thin, 207, false)).toBe("out");
  });

  it("snaps an edge to a cue with a guide, and Alt (no targets) drags freely", () => {
    const drag = beginDrag("in", view, range, 200, false);
    const snapped = dragTo(drag, 105, context);
    expect(snapped.range).toEqual({ startMs: 1000, endMs: 5000 });
    expect(snapped.guideMs).toBe(1000);
    const free = dragTo(drag, 105, { ...context, targets: null });
    expect(free.range.startMs).toBe(1050);
    expect(free.guideMs).toBeNull();
  });

  it("snaps the out edge to the playhead", () => {
    const out = dragTo(beginDrag("out", view, range, 500, false), 744, context);
    expect(out.range.endMs).toBe(7500);
    expect(out.guideMs).toBe(7500);
  });

  it("moves the whole range and lets the nearer edge snap", () => {
    const drag = beginDrag("body", view, range, 300, false);
    const moved = dragTo(drag, 444, context);
    expect(moved.range).toEqual({ startMs: 3500, endMs: 6500 });
    expect(moved.guideMs).toBe(6500);
    expect(dragTo(drag, 301, context).range).toBe(range);
    expect(isClick(drag, 301)).toBe(true);
  });

  it("draws a new range on the empty track and a click there only moves the playhead", () => {
    const drag = beginDrag("track", view, range, 700, false);
    expect(dragTo(drag, 701, context).range).toBe(range);
    expect(isClick(drag, 701)).toBe(true);
    const drawn = dragTo(drag, 1000, { ...context, targets: null });
    expect(drawn.range).toEqual({ startMs: 7000, endMs: 10_000 });
    expect(isClick(drag, 1000)).toBe(false);
  });

  it("scrubs the playhead on the ruler and pans with Space or the middle button", () => {
    expect(dragTo(beginDrag("ruler", view, range, 0, false), 250, context).playheadMs).toBe(2500);
    const wide = { ...view, pxPerSec: 10 };
    const panned = dragTo(beginDrag("body", wide, range, 500, true), 400, { ...context, view: wide });
    expect(panned.view.leftMs).toBe(10_000);
    expect(panned.range).toBe(range);
  });
});

describe("drawing only what is on screen", () => {
  it("finds the first cue that ends after a time", () => {
    expect(firstEndingAfter(CUES, 0)).toBe(0);
    expect(firstEndingAfter(CUES, 3000)).toBe(1);
    expect(firstEndingAfter(CUES, 5000)).toBe(1);
    expect(firstEndingAfter(CUES, 12_000)).toBe(3);
  });
});
