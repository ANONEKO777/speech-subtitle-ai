import { describe, expect, it } from "vitest";
import { CLIP_S, clipSpan } from "./clip";

describe("the 30 s clip", () => {
  it("runs 30 s from the position, or to the end of the video when that comes first", () => {
    expect(clipSpan(10, 120)).toEqual({ startS: 10, endS: 40 });
    expect(clipSpan(100, 120)).toEqual({ startS: 100, endS: 120 });
    expect(clipSpan(119, 120)).toEqual({ startS: 119, endS: 120 });
  });

  it("makes the last 30 s when under a second is left, which the backend would refuse", () => {
    expect(clipSpan(119.4, 120)).toEqual({ startS: 90, endS: 120 });
    expect(clipSpan(120, 120)).toEqual({ startS: 90, endS: 120 });
    expect(clipSpan(5.2, 5.5)).toEqual({ startS: 0, endS: 5.5 });
  });

  it("goes 30 s on when the length is not known", () => {
    expect(clipSpan(10, 0)).toEqual({ startS: 10, endS: 10 + CLIP_S });
    expect(clipSpan(10, Number.NaN)).toEqual({ startS: 10, endS: 10 + CLIP_S });
  });
});
