// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import type { TermConflict, TermList } from "../api/termLists";
import { CHOICE_KEY, mergeConflicts, pickFor, pruneChoice, readLastChoice, rememberChoice, toggleList } from "./choice";

const list = (id: string): TermList => ({ id, name: id.toUpperCase(), langs: [], entries: [] });
const LIBRARY = [list("a"), list("b"), list("c")];

beforeEach(() => localStorage.clear());

describe("turning lists on and off", () => {
  it("keeps the lists that are on in the order of the library, whatever order they were turned on in", () => {
    const first = toggleList({ lists: [], prefer: {} }, "c", LIBRARY);
    const both = toggleList(first, "a", LIBRARY);
    expect(both.lists).toEqual(["a", "c"]);
  });

  it("drops the pick of a list that is turned off", () => {
    const choice = { lists: ["a", "b"], prefer: { dd: "b", ee: "a" } };
    expect(toggleList(choice, "b", LIBRARY)).toEqual({ lists: ["a"], prefer: { ee: "a" } });
  });

  it("records the pick of a list for a term", () => {
    expect(pickFor({ lists: ["a", "b"], prefer: {} }, "dd", "b").prefer).toEqual({ dd: "b" });
  });
});

describe("the lists last used", () => {
  it("come back from the window's storage", () => {
    rememberChoice({ lists: ["a", "b"], prefer: { dd: "b" } });
    expect(readLastChoice()).toEqual({ lists: ["a", "b"], prefer: { dd: "b" } });
  });

  it("are none when the storage holds nothing or something broken", () => {
    expect(readLastChoice()).toEqual({ lists: [], prefer: {} });
    localStorage.setItem(CHOICE_KEY, "{not json");
    expect(readLastChoice()).toEqual({ lists: [], prefer: {} });
  });

  it("lose the ids of lists that no longer exist, and the picks that named them", () => {
    const choice = { lists: ["a", "gone"], prefer: { dd: "gone", ee: "a" } };
    expect(pruneChoice(choice, LIBRARY)).toEqual({ lists: ["a"], prefer: { ee: "a" } });
  });

  it("stay the same object when every list still exists", () => {
    const choice = { lists: ["a"], prefer: {} };
    expect(pruneChoice(choice, LIBRARY)).toBe(choice);
  });
});

describe("terms that differ, asked for several languages", () => {
  const conflict = (text: Record<string, string>): TermConflict => ({
    key: "dd",
    term: "Dee Dee",
    options: Object.entries(text).map(([list, t]) => ({ list, text: t })),
    chosen: "a",
  });

  it("shows a term once, with the wordings of each language the list gives", () => {
    const merged = mergeConflicts([[conflict({ a: "X", b: "Y" })], [conflict({ a: "X2", b: "Y" })]]);
    expect(merged).toHaveLength(1);
    expect(merged[0]?.options).toEqual([
      { list: "a", text: "X / X2" },
      { list: "b", text: "Y" },
    ]);
  });

  it("keeps a term that only one language has", () => {
    expect(mergeConflicts([[], [conflict({ a: "X", b: "Y" })]])).toHaveLength(1);
  });
});
