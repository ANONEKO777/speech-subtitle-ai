import { describe, expect, it } from "vitest";
import type { TermList } from "../api/termLists";
import { LIMITS, blankDraft, bodyOf, draftOf, fingerprint, problemsOf, rowHas, splitSaid, withRow } from "./draft";
import { fileNameFor, flaggedRows } from "./problemText";

const LIST: TermList = { id: "a", name: "Games", langs: ["zh-TW", "ja"], entries: [{ said: ["Dee Dee", "dede"], wanted: { "zh-TW": "DD" }, note: "king" }] };

describe("a new list", () => {
  it("has one empty row to type in, which saving drops while it stays empty", () => {
    const draft = { ...blankDraft(["zh-TW"]), name: "New" };
    expect(draft.rows).toHaveLength(1);
    expect(bodyOf(draft).entries).toEqual([]);
  });
});

describe("the spellings of a term", () => {
  it("are told apart by | and trimmed, and an empty one is dropped", () => {
    expect(splitSaid(" Dee Dee | dede || ")).toEqual(["Dee Dee", "dede"]);
  });

  it("show in a cell and split back into the same entry", () => {
    const draft = draftOf(LIST);
    expect(draft.rows[0]?.said).toBe("Dee Dee | dede");
    expect(bodyOf(draft).entries).toEqual(LIST.entries);
  });
});

describe("what is saved", () => {
  it("leaves out a row nobody typed in, and a language left empty", () => {
    const draft = withRow(withRow({ ...draftOf(LIST), rows: draftOf(LIST).rows }));
    expect(draft.rows).toHaveLength(3);
    expect(bodyOf(draft).entries).toHaveLength(1);
    expect(bodyOf(draft).entries[0]?.wanted).toEqual({ "zh-TW": "DD" });
  });

  it("trims the name and keeps the columns in order", () => {
    expect(bodyOf({ ...draftOf(LIST), name: "  Games  " })).toMatchObject({ name: "Games", langs: ["zh-TW", "ja"] });
  });

  it("is unchanged by a blank row and changed by a typed one", () => {
    const base = draftOf(LIST);
    expect(fingerprint(withRow(base))).toBe(fingerprint(base));
    expect(fingerprint({ ...base, name: "Other" })).not.toBe(fingerprint(base));
  });
});

describe("what the backend would refuse", () => {
  const typed = (said: string, extra: Partial<ReturnType<typeof draftOf>["rows"][number]> = {}) => ({ ...withRow(blankDraft(["ja"])), name: "L", rows: [{ key: 0, said, wanted: {}, note: "", ...extra }] });

  it("finds an empty name, a name another list has, and a name that is too long", () => {
    expect(problemsOf(blankDraft([]), [])).toEqual([{ code: "nameEmpty" }]);
    expect(problemsOf({ ...blankDraft([]), name: " GAMES " }, ["games"])).toEqual([{ code: "nameTaken" }]);
    expect(problemsOf({ ...blankDraft([]), name: "x".repeat(LIMITS.name + 1) }, [])).toEqual([{ code: "nameLong", limit: LIMITS.name }]);
  });

  it("names the row that has a translation or a note but no spelling", () => {
    expect(problemsOf(typed("", { note: "only a note" }), [])).toEqual([{ code: "spelling", row: 1 }]);
    expect(problemsOf(typed(" | "), [])).toEqual([{ code: "spelling", row: 1 }]);
    expect(problemsOf(typed(""), [])).toEqual([]);
  });

  it("finds a newline in a cell and a cell over its limit", () => {
    expect(problemsOf(typed("a\nb"), [])).toEqual([{ code: "newline", row: 1 }]);
    expect(problemsOf(typed("a", { note: "n".repeat(LIMITS.note + 1) }), [])).toEqual([{ code: "long", row: 1, limit: LIMITS.note }]);
  });

  it("has nothing to say about a good list", () => {
    expect(problemsOf(draftOf(LIST), ["Other"])).toEqual([]);
  });

  it("lists the rows to mark, counting from 1, and not the name", () => {
    expect([...flaggedRows([{ code: "nameEmpty" }, { code: "spelling", row: 3 }, { code: "newline", row: null }])]).toEqual([3]);
  });
});

describe("the filter above a long table", () => {
  it("matches any cell without regard to case, and everything when empty", () => {
    const row = draftOf(LIST).rows[0]!;
    expect(rowHas(row, "DEDE")).toBe(true);
    expect(rowHas(row, "king")).toBe(true);
    expect(rowHas(row, "dd")).toBe(true);
    expect(rowHas(row, "zzz")).toBe(false);
    expect(rowHas(row, "  ")).toBe(true);
  });
});

describe("the name given to the save dialog", () => {
  it("has no folder and no character a file name may not hold", () => {
    expect(fileNameFor('a/b\\c:d*?"<>|', "csv")).toBe("a_b_c_d______.csv");
  });

  it("falls back to a plain name", () => {
    expect(fileNameFor("   ", "json")).toBe("term-list.json");
    expect(fileNameFor("..", "csv")).toBe("term-list.csv");
  });
});
