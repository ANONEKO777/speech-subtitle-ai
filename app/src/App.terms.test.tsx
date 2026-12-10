// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type Batch, EMPTY_BATCH } from "./batch/model";
import { I18nProvider } from "./i18n/I18nProvider";
import { CHOICE_KEY } from "./terms/choice";

/**
 * Term lists through the whole window: the lists turned on at the import (also across the wait for the video
 * language), the lists a project has on, and correcting a translation with them with its review. What the
 * person sees and what is sent to the backend.
 */

const backend = { port: 1, token: "t" };
const batch: Batch = EMPTY_BATCH;

vi.mock("@tauri-apps/api/core", () => ({ convertFileSrc: (p: string) => p, invoke: () => Promise.resolve(null) }));
vi.mock("./api/backend", () => ({
  watchBackend: (onStatus: (s: unknown) => void) => {
    onStatus({ kind: "ready", backend });
    return Promise.resolve(() => undefined);
  },
  allowVideo: () => Promise.resolve(),
  watchDrops: () => Promise.resolve(() => undefined),
  openFolder: () => Promise.resolve(),
  pickFolder: () => Promise.resolve(null),
  pickVideo: () => Promise.resolve(null),
  pickVideos: () => Promise.resolve([]),
  pickTextFile: () => Promise.resolve(null),
  saveExport: () => Promise.resolve(null),
}));
vi.mock("./batch/useBatch", () => ({ useBatch: () => batch }));
vi.mock("./batch/notify", () => ({ notifyWindows: () => Promise.resolve() }));
vi.mock("./manage/api", async (orig) => ({ ...(await orig<typeof import("./manage/api")>()), fetchSetup: () => Promise.resolve({ profile: "gpu-24gb", missing: [], downloadBytes: 0 }) }));
import { App } from "./App";

const target = (code: string, name: string) => ({ code, name, native_name: name, experimental: false });
const languages = {
  default: "zh-TW",
  languages: [
    { code: "zh-TW", name: "Traditional Chinese", native_name: "Traditional Chinese", quality: "stable" },
    { code: "en", name: "English", native_name: "English", quality: "stable" },
  ],
  sources: [{ code: "ja", available: true, targets: [target("zh-TW", "Traditional Chinese"), target("en", "English")] }],
};

const LIBRARY = [
  { id: "a", name: "Games", langs: ["zh-TW"], entries: [{ said: ["Dee Dee"], wanted: { "zh-TW": "DD king" }, note: "" }] },
  { id: "b", name: "Anime", langs: ["zh-TW"], entries: [{ said: ["Dee Dee"], wanted: { "zh-TW": "DD lord" }, note: "" }] },
];

type Fix = { id: number; before: string; after: string; terms: string[]; suggested?: boolean; state: "applied" | "undone" | "suggested" | "changed" };
interface Fake {
  /** The lists the project has on, as the backend keeps them. */
  chosen: { lists: string[]; prefer: Record<string, string> };
  job: { id: string; kind: string } | null;
  report: { looked: number; unchecked: number; fixes: Fix[] } | null;
  line: string;
}
let fake: Fake;
let sent: { method: string; path: string; body: unknown }[];
let cueReads: number;
let releaseDetect: (() => void) | null;
let detectHeld: boolean;

const done = { translate: { status: "done" } };
const translatedProject = () => ({
  id: "p1",
  video_path: "C:/invented/talk.mp4",
  active_job: fake.job?.id ?? null,
  active_job_kind: fake.job?.kind ?? null,
  active_job_source: fake.job ? "ja" : null,
  active_job_target: fake.job ? "zh-TW" : null,
  active_lang: "zh-TW",
  source_lang: "ja",
  keep_script: false,
  steps: done,
  languages: { "zh-TW": done },
  failed_cues: {},
  recognition: { revision: 1, current: 1, older: false, dismissed: 0 },
  previous: null,
  rerun: null,
});
const newProject = () => ({ ...translatedProject(), id: "p9", video_path: "C:/invented/new.mp4", steps: {}, languages: {}, active_job: null, active_job_kind: null });

const reportBody = () =>
  fake.report === null
    ? { report: null }
    : { report: { lang: "zh-TW", made_at_ms: 1, looked: fake.report.looked, unchecked: fake.report.unchecked, fixes: fake.report.fixes } };

function answer(method: string, url: URL, body: unknown): { status: number; body: unknown } | Promise<{ status: number; body: unknown }> {
  const ok = (value: unknown) => ({ status: 200, body: value });
  const path = url.pathname;
  if (path === "/api/languages") return ok(languages);
  if (path === "/api/languages/detect") {
    const reply = ok({ detected: "ja", suggested: "ja", mixed_unavailable: null, confidence: 0.9, sure: true, shares: { ja: 0.9, en: 0.1 }, clear: 20, samples: [] });
    return detectHeld ? new Promise((resolve) => (releaseDetect = () => resolve(reply))) : reply;
  }
  if (path === "/api/problems") return ok({ problems: [] });
  if (path === "/api/settings") return ok({ ui_language: "en", llm: { source: "builtin" }, cloud_consent_text: "", problem: null, storage: { user_data: "u", models_dir: "m", custom_models_dir: null } });
  if (path === "/api/term-lists") return ok({ lists: LIBRARY });
  if (path === "/api/term-lists/conflicts") {
    const asked = (body as { term_lists: { lists: string[]; prefer: Record<string, string> } }).term_lists;
    if (asked.lists.length < 2) return ok({ conflicts: [] });
    return ok({ conflicts: [{ key: "dee dee", term: "Dee Dee", options: [{ list: "a", text: "DD king" }, { list: "b", text: "DD lord" }], chosen: asked.prefer["dee dee"] ?? "a" }] });
  }
  if (path === "/api/projects" && method === "POST") return ok((body as { video_path: string }).video_path.endsWith("new.mp4") ? newProject() : translatedProject());
  if (path === "/api/projects")
    return ok({ projects: [{ id: "p1", video_path: "C:/invented/talk.mp4", title: "talk", exists: true, langs: ["zh-TW"], source_lang: "ja", older_recognition: false, duration_s: 60, position_s: 0, opened_at_ms: 0, rerun_job: null }], unfinished: [] });
  if (path === "/api/projects/p1") return ok(translatedProject());
  if (path === "/api/projects/p9/jobs") return { status: 202, body: { id: "job9" } };
  if (path === "/api/projects/p1/subtitles") {
    cueReads += 1;
    return ok({ cues: [{ id: 1, start_ms: 1000, end_ms: 2000, src: "Dee Dee.", lang: "ja", zh: fake.line }] });
  }
  if (path === "/api/projects/p1/edits") return ok({ ids: [] });
  if (path === "/api/projects/p1/summary") return { status: 409, body: { detail: "none" } };
  if (path === "/api/projects/p1/playback") return ok({ position_s: 0, duration_s: 60, offset_ms: 0 });
  if (path === "/api/projects/p1/term-lists" && method === "GET") return ok(fake.chosen);
  if (path === "/api/projects/p1/term-lists") {
    fake.chosen = body as Fake["chosen"];
    return ok(fake.chosen);
  }
  if (path === "/api/projects/p1/term-fix" && method === "POST") {
    fake.job = { id: "fix1", kind: "term_fix" };
    return { status: 202, body: { id: "fix1", kind: "term_fix" } };
  }
  if (path === "/api/projects/p1/term-fix" && method === "GET") return ok(reportBody());
  if (path === "/api/projects/p1/term-fix" && method === "DELETE") {
    fake.report = null;
    return ok({ report: null });
  }
  if (path === "/api/projects/p1/term-fix/undo" || path === "/api/projects/p1/term-fix/redo") {
    const ids = (body as { ids: number[] }).ids;
    const undo = path.endsWith("undo");
    for (const f of fake.report?.fixes ?? []) if (ids.includes(f.id)) f.state = !undo ? "applied" : f.suggested ? "suggested" : "undone";
    fake.line = undo ? "DD? is king" : "DD king is here";
    return ok(reportBody());
  }
  if (path === "/api/jobs/fix1/cancel") return ok({});
  return ok({});
}

class Events {
  static all: Events[] = [];
  onerror: (() => void) | null = null;
  closed = false;
  private readonly listeners = new Map<string, (e: { data: string }) => void>();
  constructor(readonly url: string) {
    Events.all.push(this);
  }
  addEventListener(name: string, listener: (e: { data: string }) => void) {
    this.listeners.set(name, listener);
  }
  close() {
    this.closed = true;
  }
  emit(name: string, data: unknown) {
    this.listeners.get(name)?.({ data: JSON.stringify(data) });
  }
}
const stream = () => {
  const open = Events.all.filter((e) => !e.closed && e.url.includes("/api/jobs/")).at(-1);
  if (!open) throw new Error("no job is being followed");
  return open;
};
const emit = (name: string, data: unknown = {}) => act(async () => stream().emit(name, data));

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("vst.wizard.skipped", "1");
  fake = { chosen: { lists: [], prefer: {} }, job: null, report: null, line: "DD? is here" };
  sent = [];
  cueReads = 0;
  detectHeld = false;
  releaseDetect = null;
  Events.all = [];
  vi.stubGlobal("EventSource", Events);
  vi.stubGlobal("IntersectionObserver", class { observe = () => undefined; disconnect = () => undefined; });
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      const body: unknown = typeof init?.body === "string" ? JSON.parse(init.body) : null;
      const at = new URL(url);
      if (method !== "GET" && at.pathname !== "/api/languages/detect" && !at.pathname.endsWith("/playback")) sent.push({ method, path: at.pathname, body });
      return Promise.resolve(answer(method, at, body)).then((r) => new Response(JSON.stringify(r.body), { status: r.status }));
    }),
  );
  Object.defineProperty(HTMLVideoElement.prototype, "requestVideoFrameCallback", { configurable: true, value: () => 1 });
  Object.defineProperty(HTMLVideoElement.prototype, "cancelVideoFrameCallback", { configurable: true, value: () => undefined });
  Object.defineProperty(HTMLMediaElement.prototype, "load", { configurable: true, value: () => undefined });
  Object.defineProperty(HTMLMediaElement.prototype, "pause", { configurable: true, value: () => undefined });
  Object.defineProperty(HTMLMediaElement.prototype, "play", { configurable: true, value: () => Promise.resolve() });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const renderApp = () =>
  render(
    <I18nProvider initial="en">
      <App />
    </I18nProvider>,
  );
const find = (id: string) => screen.findByTestId(id);
const get = (id: string) => screen.getByTestId(id) as HTMLButtonElement;
const there = (id: string) => screen.queryByTestId(id) !== null;
const click = (id: string) => fireEvent.click(get(id));
const jobBody = () => sent.find((s) => s.path === "/api/projects/p9/jobs")?.body as { term_lists?: { lists: string[]; prefer: Record<string, string> } } | undefined;

async function player() {
  renderApp();
  await find("lib-play-p1");
  click("lib-play-p1");
  await find("terms-correct");
}
const importNew = () => {
  fireEvent.change(get("video-path"), { target: { value: "C:/invented/new.mp4" } });
  click("import");
};

describe("the lists turned on at the import", () => {
  it("go with the job, with the pick made for a term the lists word differently", async () => {
    renderApp();
    await find("term-pick");
    click("term-pick");
    fireEvent.click(await find("term-pick-list-a"));
    fireEvent.click(await find("term-pick-list-b"));
    const lord = (await find("term-conflict-dee dee-b")) as HTMLInputElement;
    expect((screen.getByTestId("term-conflict-dee dee-a") as HTMLInputElement).checked).toBe(true);
    fireEvent.click(lord);
    await waitFor(() => expect(lord.checked).toBe(true));
    importNew();
    await waitFor(() => expect(jobBody()).toBeDefined());
    expect(jobBody()?.term_lists).toEqual({ lists: ["a", "b"], prefer: { "dee dee": "b" } });
  });

  it("are the ones the person used last time, and a list that no longer exists is dropped", async () => {
    localStorage.setItem(CHOICE_KEY, JSON.stringify({ lists: ["b", "deleted"], prefer: { x: "deleted" } }));
    renderApp();
    await waitFor(() => expect(get("term-pick").dataset["on"]).toBe("1"));
    expect(JSON.parse(localStorage.getItem(CHOICE_KEY) ?? "{}")).toEqual({ lists: ["b"], prefer: {} });
  });

  it("stay as asked when the video language has to be settled first", async () => {
    detectHeld = true;
    renderApp();
    await find("term-pick");
    click("term-pick");
    fireEvent.click(await find("term-pick-list-a"));
    importNew();
    await waitFor(() => expect(releaseDetect).not.toBeNull());
    fireEvent.click(await find("term-pick-list-b"));
    await act(async () => releaseDetect?.());
    await waitFor(() => expect(jobBody()).toBeDefined());
    expect(jobBody()?.term_lists?.lists).toEqual(["a"]);
  });

  it("send an empty choice when none is on, so the video does not keep older ones", async () => {
    renderApp();
    await find("term-pick");
    importNew();
    await waitFor(() => expect(jobBody()).toBeDefined());
    expect(jobBody()?.term_lists).toEqual({ lists: [], prefer: {} });
  });
});

describe("the lists a project has on", () => {
  it("are read when the player opens and written when they change", async () => {
    fake.chosen = { lists: ["a"], prefer: {} };
    await player();
    await waitFor(() => expect(get("term-pick").dataset["on"]).toBe("1"));
    click("term-pick");
    fireEvent.click(await find("term-pick-list-b"));
    await waitFor(() => expect(sent.some((s) => s.method === "PUT" && s.path === "/api/projects/p1/term-lists")).toBe(true));
    expect(fake.chosen.lists).toEqual(["a", "b"]);
  });

  it("opens the settings page on the term lists from the picker", async () => {
    await player();
    click("term-pick");
    click("term-pick-manage");
    await find("terms-section");
    expect(get("section-terms").getAttribute("aria-current")).toBe("page");
  });
});

describe("correcting with term lists", () => {
  it("is off, and says why, while no list is on", async () => {
    await player();
    expect(get("terms-correct").disabled).toBe(true);
    expect(get("terms-correct").title).toBe("Turn on a term list first");
  });

  it("runs inline with a cancel, then shows each fix and reads the cues again", async () => {
    fake.chosen = { lists: ["a"], prefer: {} };
    await player();
    await waitFor(() => expect(get("terms-correct").disabled).toBe(false));
    const reads = cueReads;
    click("terms-correct");
    await find("term-fix-run");
    expect(there("importing")).toBe(false);
    expect(sent.find((s) => s.path === "/api/projects/p1/term-fix")?.body).toEqual({ target_lang: "zh-TW" });
    await emit("progress", { step: "translate", fraction: 0.5, overall: 0.5 });
    expect(get("term-fix-run").textContent).toContain("50%");
    fake.line = "DD king is here";
    fake.report = { looked: 12, unchecked: 2, fixes: [{ id: 1, before: "DD? is here", after: "DD king is here", terms: ["DD king"], state: "applied" }] };
    await emit("done", { overall: 1 });
    await find("term-fix-panel");
    expect(there("term-fix-run")).toBe(false);
    expect(get("term-fix-row-1").textContent).toContain("DD? is here");
    expect(get("term-fix-row-1").querySelector("mark")?.textContent).toBe("DD king");
    expect(get("term-fix-counts").textContent).toContain("12 lines were checked");
    expect(get("term-fix-counts").textContent).toContain("2 lines could not be checked");
    await waitFor(() => expect(cueReads).toBeGreaterThan(reads));
    await waitFor(() => expect(get("cue-1").textContent).toContain("DD king is here"));
  });

  it("can be cancelled while it runs", async () => {
    fake.chosen = { lists: ["a"], prefer: {} };
    await player();
    await waitFor(() => expect(get("terms-correct").disabled).toBe(false));
    click("terms-correct");
    await find("term-fix-run");
    click("term-fix-cancel");
    await waitFor(() => expect(sent.some((s) => s.path === "/api/jobs/fix1/cancel")).toBe(true));
    await emit("cancelled");
    await waitFor(() => expect(there("term-fix-run")).toBe(false));
    expect(there("term-fix-panel")).toBe(false);
  });

  it("says why it failed", async () => {
    fake.chosen = { lists: ["a"], prefer: {} };
    await player();
    await waitFor(() => expect(get("terms-correct").disabled).toBe(false));
    click("terms-correct");
    await find("term-fix-run");
    await emit("failed", { error: "the model stopped" });
    expect((await find("term-fix-error")).textContent).toContain("the model stopped");
  });

  describe("the review", () => {
    const report = (): Fake["report"] => ({
      looked: 3,
      unchecked: 0,
      fixes: [
        { id: 1, before: "DD? is here", after: "DD king is here", terms: ["DD king"], state: "applied" },
        { id: 2, before: "old", after: "DD king", terms: ["DD king"], state: "changed" },
      ],
    });

    it("is there again when a project that has one is opened", async () => {
      fake.report = report();
      await player();
      expect(await find("term-fix-panel")).toBeDefined();
      expect(get("term-fix-state-2").textContent).toBe("Edited since");
      expect(there("term-fix-undo-2")).toBe(false);
    });

    it("undoes one fix, redoes it, and undoes all, each reading the cues again", async () => {
      fake.report = report();
      await player();
      await find("term-fix-panel");
      const reads = cueReads;
      click("term-fix-undo-1");
      await find("term-fix-redo-1");
      expect(sent.find((s) => s.path.endsWith("/undo"))?.body).toEqual({ ids: [1] });
      expect(get("term-fix-state-1").textContent).toBe("Undone");
      await waitFor(() => expect(cueReads).toBeGreaterThan(reads));
      click("term-fix-redo-1");
      await find("term-fix-undo-1");
      click("term-fix-undo-all");
      await find("term-fix-redo-1");
      expect(sent.filter((s) => s.path.endsWith("/undo")).map((s) => s.body)).toEqual([{ ids: [1] }, { ids: [1] }]);
      expect(get("term-fix-undo-all").disabled).toBe(true);
    });

    it("applies a suggestion with one click, and its undo makes it a suggestion again", async () => {
      fake.report = {
        looked: 0,
        unchecked: 0,
        fixes: [{ id: 1, before: "DD? is here", after: "DD king is here", terms: ["DD king"], suggested: true, state: "suggested" }],
      };
      await player();
      await find("term-fix-panel");
      expect(get("term-fix-state-1").textContent).toBe("Suggestion, not applied yet");
      expect(get("term-fix-offered").textContent).toContain("1 line has a suggestion");
      expect(there("term-fix-undo-all")).toBe(false);
      expect(there("term-fix-undo-1")).toBe(false);
      const reads = cueReads;
      click("term-fix-apply-1");
      await find("term-fix-undo-1");
      expect(sent.find((s) => s.path.endsWith("/redo"))?.body).toEqual({ ids: [1] });
      expect(get("term-fix-state-1").textContent).toBe("Fixed");
      await waitFor(() => expect(cueReads).toBeGreaterThan(reads));
      click("term-fix-undo-1");
      await find("term-fix-apply-1");
      expect(get("term-fix-state-1").textContent).toBe("Suggestion, not applied yet");
    });

    it("closes with Done and stays closed", async () => {
      fake.report = report();
      await player();
      await find("term-fix-panel");
      click("term-fix-done");
      await waitFor(() => expect(there("term-fix-panel")).toBe(false));
      expect(sent.some((s) => s.method === "DELETE" && s.path === "/api/projects/p1/term-fix")).toBe(true);
    });
  });

  it("is followed in the player, and not as an import, when the project is opened while it runs", async () => {
    fake.chosen = { lists: ["a"], prefer: {} };
    fake.job = { id: "fix1", kind: "term_fix" };
    renderApp();
    await find("lib-play-p1");
    click("lib-play-p1");
    await find("term-fix-run");
    expect(there("importing")).toBe(false);
    expect(get("terms-correct").disabled).toBe(true);
  });
});

describe("a term list typed in the settings and not saved", () => {
  const typeNewList = async (name: string) => {
    renderApp();
    await find("settings-open");
    click("settings-open");
    click("section-terms");
    click(await find("terms-new").then(() => "terms-new"));
    fireEvent.change(get("terms-name"), { target: { value: name } });
  };
  const nameOnScreen = async () => {
    click("section-terms");
    return ((await find("terms-name")) as HTMLInputElement).value;
  };

  it("is still there after leaving by another section of the settings", async () => {
    await typeNewList("Draft list");
    click("section-models");
    await waitFor(() => expect(there("terms-section")).toBe(false));
    expect(get("terms-unsaved").getAttribute("aria-label")).toBe("Unsaved term list");
    expect(await nameOnScreen()).toBe("Draft list");
    expect(there("terms-unsaved")).toBe(false);
  });

  it("is still there after leaving the settings for the home screen", async () => {
    await typeNewList("Draft list");
    click("home");
    await waitFor(() => expect(there("settings-page")).toBe(false));
    click("settings-open");
    await find("settings-page");
    expect(there("terms-unsaved")).toBe(true);
    expect(await nameOnScreen()).toBe("Draft list");
  });

  it("is gone once it is discarded with Back, and a list that was only opened is not kept", async () => {
    await typeNewList("Draft list");
    click("terms-back");
    click("terms-discard-yes");
    click("section-models");
    click("settings-open");
    click("settings-open");
    await find("settings-page");
    expect(there("terms-unsaved")).toBe(false);
    click("section-terms");
    await find("terms-new");
    expect(there("terms-name")).toBe(false);
  });
});
