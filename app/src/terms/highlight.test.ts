import { describe, expect, it } from "vitest";
import { highlight } from "./highlight";

describe("marking the wanted terms in a line", () => {
  it("cuts the line into the term and the text around it", () => {
    expect(highlight("這是帝帝帝大王的城", ["帝帝帝大王"])).toEqual([
      { text: "這是", hit: false },
      { text: "帝帝帝大王", hit: true },
      { text: "的城", hit: false },
    ]);
  });

  it("marks every place the term stands, and the longest term first", () => {
    expect(highlight("ab abc ab", ["ab", "abc"]).filter((p) => p.hit).map((p) => p.text)).toEqual(["ab", "abc", "ab"]);
  });

  it("gives the whole line when no term is in it, or none was given", () => {
    expect(highlight("hello", ["x"])).toEqual([{ text: "hello", hit: false }]);
    expect(highlight("hello", [])).toEqual([{ text: "hello", hit: false }]);
    expect(highlight("", ["x"])).toEqual([]);
  });
});
