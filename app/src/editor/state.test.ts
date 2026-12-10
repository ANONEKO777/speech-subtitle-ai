import { describe, expect, it } from "vitest";
import type { Cue } from "../player/cues";
import { edited, fresh, undoPlan, undone } from "./state";

const cue = (id: number, zh: string): Cue => ({ id, startMs: id * 1000, endMs: id * 1000 + 900, src: `en${id}`, lang: "en", zh });
const start = fresh([cue(1, "一"), cue(2, "二"), cue(3, "")], [2]);

describe("edit state", () => {
  it("marks an edited cue and remembers what it was", () => {
    const next = edited(start, [cue(1, "壹")]);
    expect(next.cues[0]?.zh).toBe("壹");
    expect([...next.edited].sort()).toEqual([1, 2]);
    expect(next.undo).toEqual([[cue(1, "一")]]);
  });

  it("undoes edits newest first and keeps the cue marked as edited", () => {
    const one = edited(start, [cue(1, "壹")]);
    const two = edited(one, [cue(1, "弌")]);
    expect(undoPlan(two)?.cues[0]?.zh).toBe("壹");
    const back = undone(two);
    expect(back.cues[0]?.zh).toBe("壹");
    expect(undone(back).cues[0]?.zh).toBe("一");
    expect(undone(undone(back)).undo).toEqual([]);
    expect(back.edited.has(1)).toBe(true);
  });

  it("undoes the lines one request translated again in one step", () => {
    const again = edited(start, [cue(1, "新一"), cue(3, "新三")]);
    expect(again.cues.map((c) => c.zh)).toEqual(["新一", "二", "新三"]);
    expect(undoPlan(again)?.cues.map((c) => c.zh)).toEqual(["一", "二", ""]);
    expect(undone(again).cues.map((c) => c.zh)).toEqual(["一", "二", ""]);
    expect(undone(again).undo).toEqual([]);
  });

  it("has nothing to undo at the start", () => {
    expect(undoPlan(start)).toBeNull();
    expect(undone(start)).toBe(start);
    expect(edited(start, [])).toBe(start);
  });
});
