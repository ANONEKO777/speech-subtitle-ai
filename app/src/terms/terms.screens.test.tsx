// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { type ReactNode } from "react";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { FixReport, TermChoice, TermList } from "../api/termLists";
import { I18nProvider } from "../i18n/I18nProvider";
import type { Locale } from "../i18n/locale";
import { NOT_ENGLISH } from "../i18n/notEnglish";
import type { Cue } from "../player/cues";
import { TermFixPanel } from "./TermFixPanel";
import { TermListPick } from "./TermListPick";
import { TermsSection } from "./TermsSection";

/**
 * The term list section of the settings, the picker with a term two lists word differently, and the review of a
 * correction, in each released language. Traditional Chinese must equal `terms.screens.zh-TW.fixture.json` (written
 * with TERMS_FIXTURE=write, then read by a person), and English must hold no Chinese, Japanese, Korean, Thai or
 * full-width character. The data is Latin, so a CJK character on the English render is text the catalog did not carry.
 */

vi.mock("../api/backend", () => ({ pickTextFile: () => Promise.resolve(null), saveExport: () => Promise.resolve(null) }));

const backend = { port: 1, token: "t" };

const LIBRARY: readonly TermList[] = [
  {
    id: "a",
    name: "Games",
    langs: ["en", "ja"],
    entries: [
      { said: ["Dee Dee", "dede"], wanted: { en: "DD the King", ja: "DD" }, note: "A king, always capitalised" },
      { said: ["Moo"], wanted: { en: "Moo" }, note: "" },
    ],
  },
  { id: "b", name: "Anime", langs: ["en"], entries: [{ said: ["Dee Dee"], wanted: { en: "DD the Lord" }, note: "" }] },
  { id: "c", name: "Empty list", langs: [], entries: [] },
];
const LANGUAGES = {
  default: "en",
  languages: [
    { code: "en", name: "English", native_name: "English", quality: "stable" },
    { code: "ja", name: "Japanese", native_name: "Japanese", quality: "stable" },
    { code: "ko", name: "Korean", native_name: "Korean", quality: "experimental" },
  ],
  sources: [],
};
const CONFLICT = { key: "dee dee", term: "Dee Dee", options: [{ list: "a", text: "DD the King" }, { list: "b", text: "DD the Lord" }], chosen: "a" };

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const path = new URL(url).pathname;
      const body = path === "/api/languages" ? LANGUAGES : path === "/api/term-lists" ? { lists: LIBRARY } : path === "/api/term-lists/conflicts" ? { conflicts: [CONFLICT] } : {};
      return Promise.resolve(new Response(JSON.stringify(body), { status: init?.method === "POST" && path === "/api/term-lists" ? 201 : 200 }));
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ATTRS = ["title", "aria-label", "placeholder", "alt", "label"] as const;
interface Harvest {
  readonly text: string;
  readonly attrs: readonly string[];
}
function harvest(root: Element): Harvest {
  const text = (root.textContent ?? "").replace(/\s+/g, " ").trim();
  const attrs: string[] = [];
  for (const node of [root, ...root.querySelectorAll("*")]) {
    for (const name of ATTRS) {
      const value = node.getAttribute(name);
      if (value) attrs.push(`${name}=${value}`);
    }
  }
  return { text, attrs };
}

const FIXTURE = "src/terms/terms.screens.zh-TW.fixture.json";
const WRITE = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env["TERMS_FIXTURE"] === "write";
interface Files {
  readFileSync: (path: string, encoding: string) => string;
  writeFileSync: (path: string, data: string, encoding: string) => void;
}
const files = async () => (await import("node:fs" as string)) as Files;
const written: Record<string, Record<string, Harvest>> = {};

const wrap = (locale: Locale, node: ReactNode) => <I18nProvider initial={locale}>{node}</I18nProvider>;
const click = (id: string) => fireEvent.click(screen.getByTestId(id));
const type = (id: string, value: string) => fireEvent.change(screen.getByTestId(id), { target: { value } });

const CUES: readonly Cue[] = [
  { id: 1, startMs: 61_000, endMs: 63_000, src: "Dee Dee", lang: "ja", zh: "DD the King is here" },
  { id: 2, startMs: 125_000, endMs: 127_000, src: "Moo", lang: "ja", zh: "Moo" },
];
const REPORT: FixReport = {
  lang: "en",
  madeAtMs: 1,
  looked: 12,
  unchecked: 2,
  auto: false,
  fixes: [
    { id: 1, before: "Dede is here", after: "DD the King is here", terms: ["DD the King"], suggested: false, state: "applied" },
    { id: 2, before: "Mu", after: "Moo", terms: ["Moo"], suggested: false, state: "undone" },
    { id: 3, before: "old", after: "DD the Lord", terms: ["DD the Lord"], suggested: false, state: "changed" },
  ],
};
const noop = () => undefined;
const fixPanel = (report: FixReport) => <TermFixPanel report={report} cues={CUES} onSeek={noop} onUndo={noop} onRedo={noop} onDone={noop} acting={false} />;

function pick(choice: TermChoice) {
  const library = { lists: LIBRARY, error: null, reload: noop };
  return <TermListPick backend={backend} library={library} choice={choice} onChange={noop} targets={["en"]} onManage={noop} />;
}

type Shot = (name: string, root?: Element) => void;
type Screen = (shot: Shot, locale: Locale) => Promise<void>;

const SCREENS: Record<string, Screen> = {
  "the lists of the settings section": async (shot, locale) => {
    const { container } = render(wrap(locale, <TermsSection backend={backend} />));
    await screen.findByTestId("terms-list-a");
    shot("lists", container);
  },
  "the editor of a list": async (shot, locale) => {
    const { container } = render(wrap(locale, <TermsSection backend={backend} />));
    await screen.findByTestId("terms-list-a");
    click("terms-list-a");
    shot("editor", container);
    click("terms-delete");
    shot("delete asked", container);
  },
  "a new list with problems": async (shot, locale) => {
    const { container } = render(wrap(locale, <TermsSection backend={backend} />));
    await screen.findByTestId("terms-list-a");
    click("terms-new");
    type("terms-note-0", "Only a note");
    click("terms-save");
    await screen.findByTestId("terms-problems");
    shot("problems", container);
  },
  "the picker with nothing on, and with two lists that word a term differently": async (shot, locale) => {
    const off = render(wrap(locale, pick({ lists: [], prefer: {} })));
    shot("off", off.container);
    cleanup();
    const { container } = render(wrap(locale, pick({ lists: ["a", "b"], prefer: {} })));
    click("term-pick");
    await screen.findByTestId("term-conflict-dee dee-b");
    shot("two on", container);
  },
  "the review of a correction": async (shot, locale) => {
    const { container } = render(wrap(locale, fixPanel(REPORT)));
    shot("fixes", container);
    cleanup();
    const none = render(wrap(locale, fixPanel({ ...REPORT, fixes: [], unchecked: 0 })));
    shot("no fixes", none.container);
    cleanup();
    const auto = render(wrap(locale, fixPanel({ ...REPORT, auto: true, unchecked: 0 })));
    shot("after translating", auto.container);
  },
};

describe.each(["zh-TW", "en"] as const)("term list screens in %s", (locale) => {
  for (const [name, screenFn] of Object.entries(SCREENS)) {
    it(name, async () => {
      const seen: Record<string, Harvest> = {};
      await screenFn((label, root) => {
        seen[label] = harvest(root ?? document.body);
      }, locale);
      expect(Object.keys(seen).length).toBeGreaterThan(0);
      if (locale === "en") {
        for (const [label, h] of Object.entries(seen)) {
          expect(NOT_ENGLISH.test(h.text), `${name} / ${label}: ${h.text}`).toBe(false);
          for (const a of h.attrs) expect(NOT_ENGLISH.test(a), `${name} / ${label}: ${a}`).toBe(false);
        }
        return;
      }
      if (WRITE) {
        written[name] = seen;
        return;
      }
      const fixture = JSON.parse((await files()).readFileSync(FIXTURE, "utf-8")) as Record<string, Record<string, Harvest>>;
      expect(Object.keys(seen), name).toEqual(Object.keys(fixture[name]!));
      for (const [label, h] of Object.entries(seen)) {
        expect(h.text, `${name} / ${label}`).toBe(fixture[name]![label]!.text);
        expect(h.attrs, `${name} / ${label}`).toEqual(fixture[name]![label]!.attrs);
      }
    });
  }
});

afterAll(async () => {
  if (WRITE) (await files()).writeFileSync(FIXTURE, `${JSON.stringify(written, null, 1)}\n`, "utf-8");
});

describe("what the English screens say", () => {
  it("counts the terms of each list and names the columns of the editor in English", async () => {
    render(wrap("en", <TermsSection backend={backend} />));
    await screen.findByTestId("terms-list-a");
    expect(screen.getByTestId("terms-list-a").textContent).toContain("2 terms");
    click("terms-list-a");
    await waitFor(() => expect(screen.getByTestId("terms-col-ja").textContent).toContain("Japanese"));
  });

  it("says the terms differ and offers each wording", async () => {
    render(wrap("en", pick({ lists: ["a", "b"], prefer: {} })));
    click("term-pick");
    await screen.findByTestId("term-conflict-dee dee-a");
    expect(screen.getByTestId("term-conflicts").textContent).toContain("DD the Lord");
  });
});
