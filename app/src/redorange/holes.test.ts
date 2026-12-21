import { describe, expect, it } from "vitest";
import { HOLE_MS, findHoles, holeAt } from "./holes";

const cue = (startS: number, endS: number) => ({ startMs: startS * 1000, endMs: endS * 1000 });

describe("findHoles", () => {
  it("finds a gap of 20 s or more between two cues, and leaves a shorter one", () => {
    const cues = [cue(0, 5), cue(10, 15), cue(40, 45), cue(64.9, 70)];
    expect(findHoles(cues, 70_000)).toEqual([{ startMs: 15_000, endMs: 40_000 }]);
  });

  it("counts the start of the video and the end up to its length", () => {
    expect(findHoles([cue(30, 35)], 100_000)).toEqual([
      { startMs: 0, endMs: 30_000 },
      { startMs: 35_000, endMs: 100_000 },
    ]);
  });

  it("takes exactly 20 s as a hole", () => {
    expect(findHoles([cue(0, 10), cue(30, 31)], 31_000)).toEqual([{ startMs: 10_000, endMs: 30_000 }]);
    expect(HOLE_MS).toBe(20_000);
  });

  it("is the whole video when there are no cues", () => {
    expect(findHoles([], 90_000)).toEqual([{ startMs: 0, endMs: 90_000 }]);
    expect(findHoles([], 10_000)).toEqual([]);
  });

  it("reads cues in any order, and a long cue covers the short ones inside it", () => {
    const cues = [cue(100, 110), cue(0, 60), cue(10, 20), cue(55, 58)];
    expect(findHoles(cues, 110_000)).toEqual([{ startMs: 60_000, endMs: 100_000 }]);
  });

  it("stops at the length of the video when a cue runs past it", () => {
    expect(findHoles([cue(0, 5), cue(50, 200)], 120_000)).toEqual([{ startMs: 5000, endMs: 50_000 }]);
  });
});

describe("holeAt", () => {
  it("names the hole that holds a time, from its start up to its end", () => {
    const holes = [cue(10, 40), cue(60, 90)];
    expect(holeAt(holes, 10_000)).toEqual(holes[0]);
    expect(holeAt(holes, 39_999)).toEqual(holes[0]);
    expect(holeAt(holes, 40_000)).toBeNull();
    expect(holeAt(holes, 75_000)).toEqual(holes[1]);
  });
});
