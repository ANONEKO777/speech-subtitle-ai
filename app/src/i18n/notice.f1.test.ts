/**
 * The sentences of the pre-release fixes (`tests/notice_scenarios_f1.py`, `_f2.py`, `_z2.py`, `_rr1.py`, `_rr3.py`, `_pl2.py`, `_del.py`, `_lx.py`, `_terms.py`, `_v3p.py`, `_v4c.py`, `_uf.py` and `_redo.py`): the English the
 * backend sends, which an English window shows unchanged, and what the other windows show in its place.
 */
import { describe, expect, it } from "vitest";
import { parseNotices, word } from "./notice";
import type { Said } from "./said";
import blockers from "./notices.f1.fixture.json";
import followUps from "./notices.f2.fixture.json";
import chinese from "./notices.z2.fixture.json";
import pin from "./notices.rr1.fixture.json";
import rerun from "./notices.rr3.fixture.json";
import polish from "./notices.pl2.fixture.json";
import deletion from "./notices.del.fixture.json";
import linux from "./notices.lx.fixture.json";
import terms from "./notices.terms.fixture.json";
import playlists from "./notices.v3p.fixture.json";
import rangeBurn from "./notices.v4c.fixture.json";
import damagedVad from "./notices.uf.fixture.json";
import redoRange from "./notices.redo.fixture.json";

interface Entry {
  readonly text: string;
  readonly notices: unknown;
  readonly zh: string;
}

const fixture = { ...blockers, ...followUps, ...chinese, ...pin, ...rerun, ...polish, ...deletion, ...linux, ...terms, ...playlists, ...rangeBurn, ...damagedVad, ...redoRange };
const SCENARIOS = Object.entries(fixture as unknown as Record<string, Entry>);
const sent = (entry: Entry): Said => ({ text: entry.text, notices: parseNotices(entry.notices) });

describe("every scenario of the pre-release fixes", () => {
  it("shows English as the backend wrote it", () => {
    for (const [name, entry] of SCENARIOS) expect(word(sent(entry), "en"), name).toBe(entry.text);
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
