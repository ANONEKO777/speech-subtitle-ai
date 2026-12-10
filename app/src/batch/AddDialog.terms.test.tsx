// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/I18nProvider";
import { CHOICE_KEY } from "../terms/choice";
import { AddDialog, rowsFor } from "./AddDialog";

/** The term lists chosen in the queue's add dialog go to the backend with the videos. */

vi.mock("../api/backend", () => ({ pickTextFile: () => Promise.resolve(null), saveExport: () => Promise.resolve(null) }));

const backend = { port: 1, token: "t" };
const languages = {
  defaultCode: "zh-TW",
  languages: [
    { code: "zh-TW", name: "Traditional Chinese", nativeName: "繁體中文（台灣）", quality: "stable" as const },
    { code: "en", name: "English", nativeName: "English", quality: "stable" as const },
  ],
  unavailable: {},
  targets: { en: [{ code: "zh-TW", name: "zh-TW", nativeName: "繁體中文（台灣）", experimental: false }] },
};
const LIBRARY = [
  { id: "a", name: "Games", langs: ["zh-TW"], entries: [{ said: ["Dee Dee"], wanted: { "zh-TW": "DD king" }, note: "" }] },
  { id: "b", name: "Anime", langs: ["zh-TW"], entries: [{ said: ["Dee Dee"], wanted: { "zh-TW": "DD lord" }, note: "" }] },
];
const CONFLICT = { key: "dee dee", term: "Dee Dee", options: [{ list: "a", text: "DD king" }, { list: "b", text: "DD lord" }], chosen: "a" };

let fetchImpl: ReturnType<typeof vi.fn>;
beforeEach(() => {
  localStorage.clear();
  fetchImpl = vi.fn((url: string, init?: RequestInit) => {
    const path = new URL(url).pathname;
    const asked = typeof init?.body === "string" ? (JSON.parse(init.body) as { term_lists?: { lists: string[]; prefer: Record<string, string> } }) : null;
    const body =
      path === "/api/term-lists"
        ? { lists: LIBRARY }
        : path === "/api/term-lists/conflicts"
          ? { conflicts: (asked?.term_lists?.lists.length ?? 0) > 1 ? [{ ...CONFLICT, chosen: asked?.term_lists?.prefer["dee dee"] ?? "a" }] : [] }
          : path === "/api/queue/items"
            ? { added: [], skipped: [] }
            : {};
    return Promise.resolve(new Response(JSON.stringify(body), { status: path === "/api/languages/detect" ? 503 : 200 }));
  });
  vi.stubGlobal("fetch", fetchImpl);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const sent = () => {
  const call = fetchImpl.mock.calls.find(([url]) => String(url).includes("/api/queue/items")) as [string, RequestInit] | undefined;
  return call ? (JSON.parse(String(call[1].body)) as { items: unknown[]; options?: { term_lists?: unknown } }) : undefined;
};
const dialog = () =>
  render(
    <I18nProvider initial="en">
      <AddDialog backend={backend} languages={languages} initial={rowsFor(["D:/a.mp4"], ["zh-TW"], "en")} onClose={() => undefined} onAdded={() => undefined} />
    </I18nProvider>,
  );
const submit = async () => {
  fireEvent.click(screen.getByTestId("add-submit"));
  await waitFor(() => expect(sent()).toBeDefined());
  return sent();
};

describe("the term lists of the add dialog", () => {
  it("go with the videos, with the pick made for a term two lists word differently", async () => {
    dialog();
    fireEvent.click(screen.getByTestId("term-pick"));
    fireEvent.click(await screen.findByTestId("term-pick-list-a"));
    fireEvent.click(await screen.findByTestId("term-pick-list-b"));
    const lord = (await screen.findByTestId("term-conflict-dee dee-b")) as HTMLInputElement;
    fireEvent.click(lord);
    await waitFor(() => expect(lord.checked).toBe(true));
    const body = await submit();
    expect(body?.options?.term_lists).toEqual({ lists: ["a", "b"], prefer: { "dee dee": "b" } });
    expect(body?.items).toEqual([{ path: "D:/a.mp4", target_lang: "zh-TW", source_lang: "en" }]);
  });

  it("start as the lists the person used last time, with the picker left closed", async () => {
    localStorage.setItem(CHOICE_KEY, JSON.stringify({ lists: ["b"], prefer: {} }));
    dialog();
    expect(screen.getByTestId("term-pick").dataset["on"]).toBe("1");
    const body = await submit();
    expect(body?.options?.term_lists).toEqual({ lists: ["b"], prefer: {} });
  });
});
