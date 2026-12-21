import { describe, expect, it } from "vitest";
import { CATALOGS } from "../i18n/catalog";

const say = (locale: keyof typeof CATALOGS, key: string): string => (CATALOGS[locale] as Readonly<Record<string, string>>)[key] ?? "";

describe("the words of the redo dialog", () => {
  it("says no hole in a way a person says it, in both Chinese catalogs", () => {
    expect(say("zh-TW", "redoRange.noHoles")).toBe("沒有連續 20 秒以上都沒有字幕的段落。");
    expect(say("zh-CN", "redoRange.noHoles")).toBe("没有连续 20 秒以上都没有字幕的片段。");
  });

  it("has a whole-minute length without the seconds part in all four languages", () => {
    expect(say("en", "redoRange.wholeMinutes")).toBe("{m} min");
    expect(say("zh-TW", "redoRange.wholeMinutes")).toBe("{m} 分鐘");
    expect(say("zh-CN", "redoRange.wholeMinutes")).toBe("{m} 分钟");
    expect(say("ja", "redoRange.wholeMinutes")).toBe("{m} 分");
  });
});
