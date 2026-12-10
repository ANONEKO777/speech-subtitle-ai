import { describe, expect, it } from "vitest";
import { type PluralTranslate, type Translate, plural, pluralZhTW, t, tZhTW } from "../i18n";
import { IDLE, type Retranslation, outcomeMessage, parseLines, progressText, reduceRetranslation } from "./retranslate";

const waiting: Retranslation = { kind: "waiting", ids: [3, 7], jobId: "j", done: 0, cancelling: false };
const tEn: Translate = (key, ...args) => t("en", key, ...args);
const pluralEn: PluralTranslate = (base, n, ...args) => plural("en", base, n, ...args);

describe("a request to translate lines again", () => {
  it("reads only well-formed lines of the done event", () => {
    const data = { lines: [{ id: 3, result: "changed" }, { id: 7, result: "kept", error: "x" }, { id: "9", result: "same" }, { id: 8, result: "odd" }] };
    expect(parseLines(data)).toEqual([
      { id: 3, result: "changed" },
      { id: 7, result: "kept" },
    ]);
    expect(parseLines(null)).toEqual([]);
  });

  it("starts running when the job does and counts the lines settled", () => {
    const running = reduceRetranslation(waiting, "status", { status: "running" });
    expect(running.kind).toBe("running");
    expect(reduceRetranslation(running, "progress", { done: 1, total: 2, cue: 3 })).toMatchObject({ kind: "running", done: 1 });
    expect(reduceRetranslation(IDLE, "progress", { done: 1 })).toBe(IDLE);
  });

  it("says where it is", () => {
    expect(progressText({ kind: "starting", ids: [1] }, tZhTW)).toBe("正在啟動模型…");
    expect(progressText(waiting, tZhTW)).toBe("等待其他工作完成…");
    expect(progressText({ ...waiting, kind: "running", done: 1 }, tZhTW)).toBe("正在重新翻譯：已完成 1／2 則");
    expect(progressText({ ...waiting, kind: "running", cancelling: true }, tZhTW)).toBe("正在取消…");
  });

  it("says what became of the lines, and offers undo only when one changed", () => {
    const lines = [
      { id: 1, result: "changed" },
      { id: 2, result: "changed" },
      { id: 3, result: "kept" },
    ] as const;
    expect(outcomeMessage(lines, tZhTW, pluralZhTW)).toBe("2 則已重新翻譯，1 則模型的回答沒有通過檢查，維持原樣。按 Ctrl+Z 可以復原。");
    expect(outcomeMessage([{ id: 1, result: "same" }], tZhTW, pluralZhTW)).toBe("1 則模型給的翻譯和原本相同。");
    expect(outcomeMessage(lines, tEn, pluralEn)).toBe(
      "2 lines translated again, 1 line kept as it was, because the model's answers failed the checks. Press Ctrl+Z to undo.",
    );
  });
});
