/**
 * The sentences of the robustness fixes (`tests/notice_scenarios_f5.py`): the English the backend
 * sends, which an English window shows unchanged, and what the other windows show in its place.
 */
import { describe, expect, it } from "vitest";
import { parseNotices, word } from "./notice";
import type { Said } from "./said";
import fixture from "./notices.f5.fixture.json";

interface Entry {
  readonly text: string;
  readonly notices: unknown;
  readonly zh: string;
}

const SCENARIOS = Object.entries(fixture as unknown as Record<string, Entry>);
const sent = (entry: Entry): Said => ({ text: entry.text, notices: parseNotices(entry.notices) });

describe("every scenario of the robustness fixes", () => {
  it("shows English as the backend wrote it, with a profile read as its name", () => {
    for (const [name, entry] of SCENARIOS) expect(word(sent(entry), "en"), name).toBe(entry.text.replace("gpu-8gb", "8 GB GPU"));
  });

  it("shows the Traditional Chinese the fixture holds", () => {
    for (const [name, entry] of SCENARIOS) expect(word(sent(entry), "zh-TW"), name).toBe(entry.zh);
  });

  it("words every notice in Simplified Chinese and Japanese and keeps its values", () => {
    for (const [name, entry] of SCENARIOS) {
      for (const locale of ["zh-CN", "ja"] as const) {
        const shown = word(sent(entry), locale);
        for (const notice of parseNotices(entry.notices)) {
          expect(shown, name).not.toContain(notice.message);
          for (const value of Object.values(notice.params)) {
            if (typeof value === "string" && value.includes("<tmp>")) expect(shown, name).toContain(value);
          }
        }
      }
    }
  });
});
