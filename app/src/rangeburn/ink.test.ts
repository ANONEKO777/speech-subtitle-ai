import { describe, expect, it } from "vitest";
import { INK, OUTSIDE_SHADE } from "./ink";

type Rgb = readonly [number, number, number];
const hex = (c: string): Rgb => [1, 3, 5].map((i) => Number.parseInt(c.slice(i, i + 2), 16)) as unknown as Rgb;
const shaded = (c: Rgb): Rgb => c.map((v) => v * (1 - OUTSIDE_SHADE)) as unknown as Rgb;
const light = (c: Rgb) => {
  const [r = 0, g = 0, b = 0] = c.map((v) => ((v / 255) ** 2.2));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: Rgb, b: Rgb) => {
  const [hi = 0, lo = 0] = [light(a), light(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

describe("the colours of the track", () => {
  it("show a line's block against the track at 3:1 or better, inside the range and outside it where the track is shaded", () => {
    const track = hex(INK.track);
    expect(contrast(hex(INK.cue), track)).toBeGreaterThanOrEqual(3);
    expect(contrast(hex(INK.cueIn), track)).toBeGreaterThanOrEqual(3);
    expect(contrast(shaded(hex(INK.cue)), shaded(track))).toBeGreaterThanOrEqual(3);
  });

  it("keep the text of a block readable on both block colours", () => {
    expect(contrast(hex(INK.cueText), hex(INK.cue))).toBeGreaterThanOrEqual(4.5);
    expect(contrast(hex(INK.cueText), hex(INK.cueIn))).toBeGreaterThanOrEqual(4.5);
  });
});
