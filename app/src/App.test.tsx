// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPTY_BATCH, type Batch, type BatchItem } from "./batch/model";
import { tZhTW } from "./i18n";
import type { JobView } from "./progress/job";
import storageProblem from "./i18n/notices.f1.fixture.json";

const backend = { port: 1, token: "t" };
let batch: Batch = EMPTY_BATCH;
let missing: unknown[] = [];
let problems: unknown[] = [];
let importRefused = false;
let summaryNow: { text: string | null; degraded: boolean; failed: boolean } | null = null;
/** The language steps of the project, when a test needs other than two finished translations. */
let stored: Record<string, unknown> | null = null;
let created: Record<string, unknown> | null = null;
let jobView: JobView = { kind: "waiting" };
let jobBodies: unknown[] = [];
let unfinished: unknown[] = [];
let translated = true;
let report: (status: unknown) => void = () => undefined;

vi.mock("@tauri-apps/api/core", () => ({ convertFileSrc: (p: string) => p, invoke: () => Promise.resolve(null) }));
vi.mock("./api/backend", () => ({
  watchBackend: (onStatus: (s: unknown) => void) => {
    report = onStatus;
    onStatus({ kind: "ready", backend });
    return Promise.resolve(() => undefined);
  },
  allowVideo: () => Promise.resolve(),
  watchDrops: () => Promise.resolve(() => undefined),
  openFolder: () => Promise.resolve(),
  pickFolder: () => Promise.resolve(null),
  pickVideo: () => Promise.resolve(null),
  pickVideos: () => Promise.resolve([]),
  saveExport: () => Promise.resolve(null),
}));
vi.mock("./batch/useBatch", () => ({ useBatch: () => batch }));
vi.mock("./batch/notify", () => ({ notifyWindows: () => Promise.resolve() }));
vi.mock("./manage/api", async (orig) => ({ ...(await orig<typeof import("./manage/api")>()), fetchSetup: () => Promise.resolve({ profile: "gpu-24gb", missing, downloadBytes: 0 }) }));
vi.mock("./summary/useSummary", () => ({ useSummary: () => summaryNow }));
vi.mock("./progress/useJob", () => ({ useJob: () => jobView }));
import { App } from "./App";

const target = (code: string, name: string, native: string, experimental = false) => ({ code, name, native_name: native, experimental });
const languages = {
  default: "zh-TW",
  languages: [
    { code: "zh-TW", name: "Traditional Chinese", native_name: "繁體中文（台灣）", quality: "stable" },
    { code: "en", name: "English", native_name: "English", quality: "stable" },
    { code: "ko", name: "Korean", native_name: "한국어", quality: "experimental" },
  ],
  sources: [
    { code: "en", available: true, targets: [target("zh-TW", "Traditional Chinese", "繁體中文（台灣）")] },
    {
      code: "ja",
      available: true,
      targets: [target("zh-TW", "Traditional Chinese", "繁體中文（台灣）"), target("en", "English", "English"), target("ko", "Korean", "한국어", true)],
    },
    { code: "zh", available: true, default_target: "en", targets: [target("ko", "Korean", "한국어", true), target("en", "English", "English")] },
  ],
};
/** The video language of the project the fake backend holds. */
let spoken = "ja";
let keptScript = false;
const steps = (lang: string) => ({ [lang]: { translate: { status: "done" } } });
const project = (id: string) => ({
  id,
  video_path: `C:/invented/${id}.mp4`,
  active_job: null,
  active_lang: spoken === "zh" ? "en" : "zh-TW",
  source_lang: spoken,
  keep_script: keptScript,
  steps: { translate: { status: "done" } },
  languages: spoken === "zh" ? steps("en") : { ...steps("zh-TW"), ...steps("en") },
  failed_cues: {},
});
const cue = { id: 1, start_ms: 0, end_ms: 1000, src: "こんにちは。", lang: "ja", zh: "你好。", en: "こんにちは。" };

const reply = (path: string, method: string): unknown => {
  if (/\/jobs$/.test(path) && method === "POST") return { id: "j1" };
  if (path === "/api/problems/dismiss") return { problems: (problems = []) };
  if (path === "/api/problems") return { problems };
  if (path.startsWith("/api/languages")) return languages;
  if (path === "/api/projects" && method === "POST" && created) return { ...project("p1"), ...created };
  if (path === "/api/projects" && method === "POST") return translated ? project("p1") : { ...project("p1"), steps: {}, languages: {} };
  if (path === "/api/projects") return { projects: [], unfinished };
  if (/^\/api\/projects\/[^/]+\/subtitles/.test(path)) return { cues: [cue] };
  if (/^\/api\/projects\/[^/]+\/edits/.test(path)) return { ids: [] };
  if (/^\/api\/projects\/[^/]+\/playback/.test(path)) return { position_s: 0, duration_s: 10, offset_ms: 0 };
  if (/^\/api\/projects\/[^/]+$/.test(path)) return { ...project("p1"), ...stored };
  return {};
};

beforeEach(() => {
  spoken = "ja";
  keptScript = false;
  localStorage.clear();
  localStorage.setItem("vst.wizard.skipped", "1");
  batch = EMPTY_BATCH;
  missing = [];
  problems = [];
  importRefused = false;
  summaryNow = null;
  jobView = { kind: "waiting" };
  jobBodies = [];
  unfinished = [];
  translated = true;
  stored = null;
  created = null;
  // jsdom has no IntersectionObserver; a card's thumbnail waits on one.
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe = () => undefined;
      disconnect = () => undefined;
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const path = new URL(url).pathname;
      const method = init?.method ?? "GET";
      if (/\/jobs$/.test(path) && method === "POST") jobBodies.push(JSON.parse(String(init?.body)));
      const status = importRefused && path === "/api/projects" && method === "POST" ? 409 : 200;
      return Promise.resolve(new Response(JSON.stringify(status === 200 ? reply(path, method) : { detail: "refused" }), { status }));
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
  vi.restoreAllMocks();
});

const item = (over: Partial<BatchItem>): BatchItem => ({
  id: "i1",
  videoPath: "C:/invented/p1.mp4",
  projectId: "p1",
  lang: "ko",
  sourceLang: "ja",
  state: "running",
  position: 0,
  step: "translate",
  progress: 0.5,
  etaS: null,
  attempts: 0,
  error: null,
  audioS: null,
  ...over,
});

const pick = (testId: string, value: string) => fireEvent.change(screen.getByTestId(testId), { target: { value } });

async function openProject() {
  render(<App />);
  await waitFor(() => expect(screen.getByTestId("source-lang")).toBeTruthy());
  pick("source-lang", "ja");
  await waitFor(() => expect(screen.getByTestId("target-lang").tagName).toBe("SELECT"));
  fireEvent.change(screen.getByTestId("video-path"), { target: { value: "C:/invented/p1.mp4" } });
  fireEvent.click(screen.getByTestId("import"));
  return screen.findByTestId("add-target");
}

describe("a file of the data folder that was set aside at the start", () => {
  const setAside = storageProblem["storage.setAside"];
  const reported = { message: setAside.text, message_notices: setAside.notices };

  it.each([
    ["the main window", true],
    ["the first-run wizard", false],
  ])("is said in %s, in the language of the window, until the person dismisses it", async (_where, skipped) => {
    if (!skipped) {
      localStorage.removeItem("vst.wizard.skipped");
      missing = [{ id: "whisper-large-v3-turbo", type: "model", sizeBytes: 1, localBuild: false }];
    }
    problems = [reported];
    render(<App />);

    const banner = await screen.findByTestId("problem-banner");
    expect(banner.textContent).toContain(setAside.zh);
    expect(screen.queryByTestId("wizard") !== null).toBe(!skipped);

    fireEvent.click(screen.getByTestId("problem-dismiss"));

    await waitFor(() => expect(screen.queryByTestId("problem-banner")).toBeNull());
  });

  it("is said when an import finds such a file while the window is open", async () => {
    render(<App />);
    await waitFor(() => expect(screen.getByTestId("source-lang")).toBeTruthy());
    problems = [reported];
    fireEvent.change(screen.getByTestId("video-path"), { target: { value: "C:/invented/p1.mp4" } });
    fireEvent.click(screen.getByTestId("import"));

    expect((await screen.findByTestId("problem-banner")).textContent).toContain(setAside.zh);
  });

  it("is said when the import that found it then fails", async () => {
    render(<App />);
    await waitFor(() => expect(screen.getByTestId("source-lang")).toBeTruthy());
    problems = [reported];
    importRefused = true;
    fireEvent.change(screen.getByTestId("video-path"), { target: { value: "C:/invented/p1.mp4" } });
    fireEvent.click(screen.getByTestId("import"));

    expect((await screen.findByTestId("problem-banner")).textContent).toContain(setAside.zh);
  });

  it("shows nothing when the start went well", async () => {
    render(<App />);
    await waitFor(() => expect(screen.getByTestId("source-lang")).toBeTruthy());

    expect(screen.queryByTestId("problem-banner")).toBeNull();
  });
});

describe("the home toolbar", () => {
  it("tells a person that an experimental subtitle language is not judged, and stops once another is picked", async () => {
    render(<App />);
    await waitFor(() => expect(screen.getByTestId("source-lang")).toBeTruthy());
    pick("source-lang", "ja");
    await waitFor(() => expect(screen.getByTestId("target-lang").tagName).toBe("SELECT"));
    expect(screen.queryByTestId("target-hint")).toBeNull();
    pick("target-lang", "ko");
    expect((await screen.findByTestId("target-hint")).textContent).toBe(tZhTW("targets.experimentalHint"));
    pick("target-lang", "en");
    await waitFor(() => expect(screen.queryByTestId("target-hint")).toBeNull());
  });
});

describe("adding a subtitle language to the open project", () => {
  it("is possible when nothing runs", async () => {
    const add = await openProject();
    expect((add as HTMLButtonElement).disabled).toBe(false);
  });

  it("is blocked, with the reason, while the queue translates this project", async () => {
    batch = { ...EMPTY_BATCH, loaded: true, items: [item({})] };
    const add = (await openProject()) as HTMLButtonElement;
    expect(add.disabled).toBe(true);
    expect(add.title).toBe("這部影片正在處理中，等它完成後才能新增字幕語言");
  });

  it("is not blocked by a job of another video", async () => {
    batch = { ...EMPTY_BATCH, loaded: true, items: [item({ projectId: "other", videoPath: "C:/invented/other.mp4" })] };
    expect(((await openProject()) as HTMLButtonElement).disabled).toBe(false);
  });

  it("is not blocked by a job of this video that has not started", async () => {
    batch = { ...EMPTY_BATCH, loaded: true, items: [item({ state: "queued", step: null })] };
    expect(((await openProject()) as HTMLButtonElement).disabled).toBe(false);
  });
});

describe("a translated Chinese project", () => {
  const jobs = () => vi.mocked(fetch).mock.calls.filter(([url, init]) => String(url).endsWith("/jobs") && init?.method === "POST");

  it("plays when imported with English picked, and adds a language as Chinese", async () => {
    spoken = "zh";
    render(<App />);
    await waitFor(() => expect(screen.getByTestId("source-lang")).toBeTruthy());
    fireEvent.change(screen.getByTestId("video-path"), { target: { value: "C:/invented/p1.mp4" } });
    fireEvent.click(screen.getByTestId("import"));
    const add = await screen.findByTestId("add-target");
    expect(jobs()).toEqual([]);

    fireEvent.click(add);
    fireEvent.click(screen.getByTestId("add-target-ko"));

    await waitFor(() => expect(jobs()).toHaveLength(1));
    expect(jobs()[0]?.[1]?.body).toBe('{"source_lang":"zh","target_lang":"ko"}');
  });

  it("plays when imported before the language list has arrived", async () => {
    spoken = "zh";
    const answer = vi.mocked(fetch).getMockImplementation()!;
    let held = false;
    vi.mocked(fetch).mockImplementation((url, init) => {
      if (held || !String(url).endsWith("/api/languages")) return answer(url, init);
      held = true;
      return new Promise<Response>(() => undefined);
    });
    render(<App />);
    await waitFor(() => expect(screen.getByTestId("source-lang")).toBeTruthy());
    pick("source-lang", "zh");
    fireEvent.change(screen.getByTestId("video-path"), { target: { value: "C:/invented/p1.mp4" } });
    fireEvent.click(screen.getByTestId("import"));
    await screen.findByTestId("add-target");
    expect(jobs()).toEqual([]);
  });
});

describe("a video whose summary never finished", () => {
  async function openSummary() {
    summaryNow = { text: null, degraded: false, failed: false };
    await openProject();
    fireEvent.click(screen.getByTestId("tab-summary"));
    return screen.getByTestId("summary-make") as HTMLButtonElement;
  }

  it("makes only the summary from the player, and says so while it runs", async () => {
    fireEvent.click(await openSummary());

    expect((await screen.findByTestId("rerun-note")).textContent).toBe(tZhTW("progress.summaryOnly"));
    expect(jobBodies).toEqual([{ summary_only: true, target_lang: "zh-TW" }]);
  });

  it("comes back to the summary when it is made", async () => {
    const make = await openSummary();
    jobView = { kind: "done", edits: { kept: 0, unmatched: 0 } };

    fireEvent.click(make);

    await waitFor(() => expect(jobBodies).toHaveLength(1));
    await waitFor(() => expect(screen.getByTestId("tab-summary").getAttribute("aria-selected")).toBe("true"));
  });

  it("cannot be asked for while the queue works on the video, and says why", async () => {
    batch = { ...EMPTY_BATCH, loaded: true, items: [item({})] };

    expect((await openSummary()).disabled).toBe(true);
    expect(screen.getByTestId("summary-blocked").textContent).toBe(tZhTW("app.summaryBlocked"));
  });
});

describe("a video whose summary alone failed", () => {
  const finished = (summarize: Record<string, unknown>) => ({
    languages: { "zh-TW": { translate: { status: "done" }, export: { status: "done" }, summarize } },
  });
  const failed = finished({ status: "failed", error: "SummaryError: invented" });
  const reason = "summarize: invented reason";

  async function importAndFail() {
    translated = false;
    jobView = { kind: "failed", error: { text: reason, notices: [] } };
    summaryNow = { text: null, degraded: false, failed: true };
    render(<App />);
    await waitFor(() => expect(screen.getByTestId("source-lang")).toBeTruthy());
    pick("source-lang", "en");
    fireEvent.change(screen.getByTestId("video-path"), { target: { value: "C:/invented/p1.mp4" } });
    fireEvent.click(screen.getByTestId("import"));
  }

  it("opens with its subtitles after a single import, says why, and offers to make the summary", async () => {
    stored = failed;
    await importAndFail();

    await screen.findByTestId("side-panel");
    expect(screen.getByTestId("tab-summary").getAttribute("aria-selected")).toBe("true");
    expect(screen.getByTestId("side-status").textContent).toBe(tZhTW("app.summaryFailed", { reason }));
    expect(screen.getByTestId("summary-empty").textContent).toContain(tZhTW("summary.failed"));
    expect((screen.getByTestId("summary-make") as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByTestId("error")).toBeNull();
  });

  it("stays on the error when the run left no finished subtitles", async () => {
    stored = { languages: { "zh-TW": { translate: { status: "failed", error: "x" } } } };
    await importAndFail();

    expect((await screen.findByTestId("error")).textContent).toContain(reason);
    expect(screen.queryByTestId("side-panel")).toBeNull();
  });

  it("opens from its failed batch row, and says the summary is missing", async () => {
    stored = failed;
    batch = { ...EMPTY_BATCH, loaded: true, items: [item({ state: "failed", lang: "zh-TW", subtitlesSummary: "missing" })] };
    render(<App />);

    fireEvent.click(await screen.findByTestId("qopen-i1"));

    await screen.findByTestId("side-panel");
    expect(screen.getByTestId("side-status").textContent).toBe(tZhTW("app.summaryNotMade"));
    expect(jobBodies).toEqual([]);
  });

  it("opens from its batch row without a run when another language of the video is unfinished", async () => {
    stored = failed;
    created = { active_lang: "ko", steps: {}, ...failed };
    batch = { ...EMPTY_BATCH, loaded: true, items: [item({ state: "failed", lang: "zh-TW", subtitlesSummary: "missing" })] };
    render(<App />);

    fireEvent.click(await screen.findByTestId("qopen-i1"));

    await screen.findByTestId("side-panel");
    expect(jobBodies).toEqual([]);
  });
});

describe("a video whose processing never reached a translation", () => {
  const stopped = { id: "p1", video_path: "C:/invented/p1.mp4", title: "p1", exists: true, source_lang: "ja", target_lang: "ko", step: "translate" };

  it("is listed on the home screen with where it stopped, and goes on in its own languages", async () => {
    unfinished = [stopped];
    translated = false;
    render(<App />);

    const card = await screen.findByTestId("unfinished-p1");
    expect(screen.getByTestId("unfinished-step-p1").textContent).toBe("停在：翻譯成한국어");
    fireEvent.click(screen.getByTestId("unfinished-resume-p1"));

    await screen.findByTestId("importing");
    expect(card.isConnected).toBe(false);
    expect(jobBodies).toEqual([{ source_lang: "ja", target_lang: "ko" }]);
  });

  it("goes on as Chinese, with the project's character setting", async () => {
    spoken = "zh";
    keptScript = true;
    unfinished = [{ ...stopped, source_lang: "zh", target_lang: "en" }];
    translated = false;
    render(<App />);

    fireEvent.click(await screen.findByTestId("unfinished-resume-p1"));

    await screen.findByTestId("importing");
    expect(jobBodies).toEqual([{ source_lang: "zh", keep_script: true, target_lang: "en" }]);
  });

  it("cannot be resumed once its video file is gone, and says that", async () => {
    unfinished = [{ ...stopped, exists: false }];
    render(<App />);

    const resume = (await screen.findByTestId("unfinished-resume-p1")) as HTMLButtonElement;
    expect(resume.disabled).toBe(true);
    expect(resume.textContent).toContain(tZhTW("player.lib.missing"));
  });
});

describe("a background service that died during a run", () => {
  async function lose() {
    translated = false;
    jobView = { kind: "failed", error: { text: "connection lost", notices: [] }, disconnected: true };
    render(<App />);
    await waitFor(() => expect(screen.getByTestId("source-lang")).toBeTruthy());
    pick("source-lang", "en");
    fireEvent.change(screen.getByTestId("video-path"), { target: { value: "C:/invented/p1.mp4" } });
    fireEvent.click(screen.getByTestId("import"));
    return screen.findByTestId("error");
  }

  it("is said without asking the person to restart the app", async () => {
    const text = (await lose()).textContent;

    expect(text).toContain("不需要重新開啟程式");
    expect(text).not.toContain("請重新啟動程式");
  });

  it("leaves the lists in reach, read again from the service that was started anew", async () => {
    await lose();
    unfinished = [{ id: "p1", video_path: "C:/invented/p1.mp4", title: "p1", exists: true, source_lang: "en", target_lang: "zh-TW", step: "asr" }];

    act(() => report({ kind: "ready", backend: { port: 2, token: "t2" } }));

    expect(await screen.findByTestId("unfinished-resume-p1")).toBeTruthy();
    expect(screen.getByTestId("error")).toBeTruthy();
    expect(vi.mocked(fetch).mock.calls.map(([url]) => String(url))).toContain("http://127.0.0.1:2/api/projects");
  });
});

describe("a window whose storage throws", () => {
  it("still opens, plays a project and changes the volume", async () => {
    const blocked = () => {
      throw new DOMException("The operation is insecure.", "SecurityError");
    };
    const read = vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked);
    const write = vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked);
    await openProject();
    const video = document.querySelector("video");
    expect(video).toBeTruthy();
    fireEvent.volumeChange(video!);
    expect(read).toHaveBeenCalled();
    expect(write).toHaveBeenCalled();
    expect(screen.getByTestId("add-target")).toBeTruthy();
  });
});
