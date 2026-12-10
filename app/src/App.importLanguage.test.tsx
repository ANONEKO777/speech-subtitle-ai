// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPTY_BATCH, type Batch } from "./batch/model";
import { tZhTW } from "./i18n";

/**
 * No new video is processed in a language that the person did not pick and that was not heard
 * clearly. Every way a video comes in is driven here: the toolbar on the home screen, in the
 * player and in the settings, and a dropped file. The add dialog has its own tests.
 */

const backend = { port: 1, token: "t" };
let drop: (paths: string[]) => void = () => undefined;

vi.mock("@tauri-apps/api/core", () => ({ convertFileSrc: (p: string) => p, invoke: () => Promise.resolve(null) }));
vi.mock("./api/backend", () => ({
  watchBackend: (onStatus: (s: unknown) => void) => {
    onStatus({ kind: "ready", backend });
    return Promise.resolve(() => undefined);
  },
  allowVideo: () => Promise.resolve(),
  watchDrops: (onDrop: (paths: string[]) => void) => {
    drop = onDrop;
    return Promise.resolve(() => undefined);
  },
  openFolder: () => Promise.resolve(),
  pickFolder: () => Promise.resolve(null),
  pickVideo: () => Promise.resolve(null),
  pickVideos: () => Promise.resolve([]),
  saveExport: () => Promise.resolve(null),
}));
const batch: Batch = EMPTY_BATCH;
vi.mock("./batch/useBatch", () => ({ useBatch: () => batch }));
vi.mock("./batch/notify", () => ({ notifyWindows: () => Promise.resolve() }));
vi.mock("./manage/api", async (orig) => ({
  ...(await orig<typeof import("./manage/api")>()),
  fetchSetup: () => Promise.resolve({ profile: "gpu-24gb", missing: [], downloadBytes: 0 }),
}));
vi.mock("./progress/useJob", () => ({ useJob: () => ({ kind: "waiting" }) }));
import { App } from "./App";

const target = (code: string, name: string) => ({ code, name, native_name: name, experimental: false });
const zhTW = target("zh-TW", "Traditional Chinese");
const languages = {
  default: "zh-TW",
  languages: [
    { code: "zh-TW", name: "Traditional Chinese", native_name: "繁體中文（台灣）", quality: "stable" },
    { code: "en", name: "English", native_name: "English", quality: "stable" },
  ],
  sources: [
    { code: "en", available: true, targets: [zhTW] },
    { code: "ja", available: true, targets: [zhTW, target("en", "English")] },
    { code: "ja+en", available: true, targets: [zhTW] },
    { code: "zh", available: true, default_target: "en", targets: [target("en", "English")] },
  ],
};

const DONE = "C:/invented/done.mp4";
const NEW = "C:/invented/new.mp4";

const project = (path: string) => {
  const finished = path === DONE;
  return {
    id: finished ? "done" : "new",
    video_path: path,
    active_job: null,
    active_lang: "zh-TW",
    source_lang: finished ? "ja" : "en",
    steps: finished ? { translate: { status: "done" } } : {},
    languages: finished ? { "zh-TW": { translate: { status: "done" } } } : {},
    failed_cues: {},
  };
};

const guess = (code: string | null, over: object = {}) => ({
  detected: code,
  suggested: code,
  mixed_unavailable: null,
  confidence: code === null ? 0 : 1,
  sure: code !== null,
  shares: { ja: code === "ja" ? 1 : 0, en: code === "en" ? 1 : 0 },
  ...over,
});

/** No term list is on, which every job says in so the project does not keep an older choice. */
const NO_TERMS = { lists: [], prefer: {} };
let jobs: unknown[] = [];
/** Videos whose project the backend is slow to open, by path, each with how to answer at last: a failure unless it opens. */
let slow: Map<string, (opens?: boolean) => void>;
let holdProjects: string[];
/** What the project of `NEW` says about a job that is already on it. */
let running: object;
/** The video that the library says a job is working on. */
let listedRunning: string | undefined;
let detections: { path: string; answer: (body: unknown, status?: number) => void; signal: AbortSignal }[] = [];

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("vst.wizard.skipped", "1");
  jobs = [];
  slow = new Map();
  holdProjects = [];
  running = {};
  listedRunning = undefined;
  detections = [];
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
      const reply = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status }));
      if (path === "/api/languages/detect") {
        return new Promise<Response>((resolve, reject) => {
          const signal = init!.signal!;
          signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
          detections.push({
            path: JSON.parse(String(init!.body)).video_path,
            answer: (body, status = 200) => resolve(new Response(JSON.stringify(body), { status })),
            signal,
          });
        });
      }
      if (path === "/api/languages") return reply(languages);
      if (/\/jobs$/.test(path) && method === "POST") {
        jobs.push(JSON.parse(String(init?.body)));
        return reply({ id: "j1" });
      }
      if (path === "/api/projects" && method === "POST") {
        const video = JSON.parse(String(init?.body)).video_path;
        if (!holdProjects.includes(video)) return reply({ ...project(video), ...(video === NEW ? running : {}) });
        return new Promise<Response>((resolve) =>
          slow.set(video, (opens) =>
            resolve(opens ? new Response(JSON.stringify({ ...project(video), ...running })) : new Response(JSON.stringify({ detail: "cannot open it" }), { status: 409 })),
          ),
        );
      }
      if (path === "/api/projects") return reply({ projects: [], unfinished: [], running: listedRunning });
      if (/\/subtitles/.test(path)) return reply({ cues: [] });
      if (/\/edits/.test(path)) return reply({ ids: [] });
      if (/\/playback/.test(path)) return reply({ position_s: 0, duration_s: 10, offset_ms: 0 });
      if (/^\/api\/projects\/[^/]+$/.test(path)) return reply(project(DONE));
      return reply({});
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
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const picker = () => screen.getByTestId("source-lang") as HTMLSelectElement;
const pick = (value: string) => fireEvent.change(picker(), { target: { value } });
const press = (testId: string) => fireEvent.click(screen.getByTestId(testId));
const settled = () => act(() => new Promise<void>((resolve) => setTimeout(resolve, 20)));

async function home() {
  render(<App />);
  await screen.findByTestId("ready");
  await waitFor(() => expect(picker().options.length).toBeGreaterThan(3));
}

function importPath(path: string) {
  fireEvent.change(screen.getByTestId("video-path"), { target: { value: path } });
  press("import");
}

async function player() {
  await home();
  importPath(DONE);
  await screen.findByTestId("side-panel");
}

async function settings() {
  await home();
  press("settings-open");
  await screen.findByTestId("settings-page");
}

async function answer(body: unknown, status?: number) {
  await waitFor(() => expect(detections.some((d) => !d.signal.aborted)).toBe(true));
  const running = detections.filter((d) => !d.signal.aborted);
  await act(async () => running.at(-1)!.answer(body, status));
}

const ENTRIES = [
  ["the toolbar on the home screen", home, () => importPath(NEW)],
  ["the toolbar in the player", player, () => importPath(NEW)],
  ["the toolbar in the settings", settings, () => importPath(NEW)],
  ["a file dropped on the home screen", home, () => act(() => drop([NEW]))],
  ["a file dropped on the player", player, () => act(() => drop([NEW]))],
] as const;

describe.each(ENTRIES)("a new video through %s", (_name, open, start) => {
  it("starts nothing until the language is heard, then runs in that language and names it", async () => {
    await open();
    start();

    await settled();
    expect(jobs).toEqual([]);
    expect(screen.getByTestId("language-gate").getAttribute("data-phase")).toBe("detecting");

    await answer(guess("ja"));

    await screen.findByTestId("importing");
    expect(jobs).toEqual([{ source_lang: "ja", target_lang: "zh-TW", term_lists: NO_TERMS }]);
    expect(screen.getByTestId("importing-source").textContent).toBe("影片語言：日文（自動偵測），字幕：繁體中文");
    expect(screen.queryByTestId("language-gate")).toBeNull();
  });

  it("asks when the language is not clear, and starts in the one the person picks", async () => {
    await open();
    start();

    await answer(guess("ja", { sure: false, confidence: 0.6 }));

    const gate = screen.getByTestId("language-gate");
    expect(gate.getAttribute("data-phase")).toBe("asking");
    expect(gate.textContent).toContain("可能是日文（信心 60%），請確認影片語言");
    expect((screen.getByTestId("language-gate-confirm") as HTMLButtonElement).disabled).toBe(true);
    expect(jobs).toEqual([]);

    press("gate-lang-ja");
    press("language-gate-confirm");

    await screen.findByTestId("importing");
    expect(jobs).toEqual([{ source_lang: "ja", target_lang: "zh-TW", term_lists: NO_TERMS }]);
    expect(screen.getByTestId("importing-source").textContent).toBe("影片語言：日文，字幕：繁體中文");
  });
});

describe("when the language cannot be told", () => {
  it.each([
    ["refused, as on a processor profile", { detail: "a CPU profile" }, 503, "無法自動偵測這部影片的語言，請選擇影片語言"],
    ["answered with something else", {}, 200, "無法自動偵測這部影片的語言，請選擇影片語言"],
    ["heard no speech", guess(null), 200, "聽不出影片裡說的是什麼語言，請選擇影片語言"],
  ])("asks when detection %s, and never takes English", async (_what, body, status, said) => {
    await home();
    importPath(NEW);

    await answer(body, status);

    expect(screen.getByTestId("language-gate").textContent).toContain(said);
    expect(screen.getAllByRole("radio").filter((r) => (r as HTMLInputElement).checked)).toEqual([]);
    expect(jobs).toEqual([]);
  });

  it("asks when detection takes too long", async () => {
    await home();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    importPath(NEW);
    await waitFor(() => expect(detections).toHaveLength(1));

    await act(() => vi.advanceTimersByTimeAsync(25_000));

    expect(detections[0]!.signal.aborted).toBe(true);
    await waitFor(() => expect(screen.getByTestId("language-gate").getAttribute("data-phase")).toBe("asking"));
    expect(jobs).toEqual([]);
  });

  it("asks about a talk in two languages that this machine cannot process", async () => {
    await home();
    importPath(NEW);

    await answer(guess("ja+en", { suggested: "ja", mixed_unavailable: "cpu", shares: { ja: 0.7, en: 0.3 } }));

    expect(screen.getByTestId("language-gate").getAttribute("data-phase")).toBe("asking");
    expect(jobs).toEqual([]);
  });
});

describe("the detecting state", () => {
  it("can be cancelled, which stops the detection and starts nothing", async () => {
    await home();
    importPath(NEW);
    await screen.findByTestId("language-gate");
    await waitFor(() => expect(detections).toHaveLength(1));

    press("language-gate-cancel");

    expect(screen.queryByTestId("language-gate")).toBeNull();
    await waitFor(() => expect(detections[0]!.signal.aborted).toBe(true));
    await settled();
    expect(jobs).toEqual([]);
    expect(screen.queryByTestId("importing")).toBeNull();
  });

  it("is left with Escape", async () => {
    await home();
    importPath(NEW);

    fireEvent.keyDown(await screen.findByTestId("language-gate"), { key: "Escape" });

    expect(screen.queryByTestId("language-gate")).toBeNull();
    expect(jobs).toEqual([]);
  });

  it("lets the person pick without waiting", async () => {
    await home();
    importPath(NEW);
    await screen.findByTestId("language-gate");

    press("language-gate-extra");
    press("gate-lang-zh");
    press("language-gate-confirm");

    await screen.findByTestId("importing");
    expect(jobs).toEqual([{ source_lang: "zh", target_lang: "en", term_lists: NO_TERMS }]);
  });

  it("stays on the list of languages when the person chose to pick, whatever is heard afterwards", async () => {
    await home();
    importPath(NEW);
    await waitFor(() => expect(detections).toHaveLength(1));

    press("language-gate-extra");
    await act(async () => detections[0]!.answer(guess("ja")));
    await settled();

    expect(screen.getByTestId("language-gate").getAttribute("data-phase")).toBe("asking");
    expect(detections[0]!.signal.aborted).toBe(true);
    expect(jobs).toEqual([]);
  });

  it("goes on with the detection that the home screen already started for the typed path", async () => {
    await home();
    fireEvent.change(screen.getByTestId("video-path"), { target: { value: NEW } });
    await waitFor(() => expect(detections).toHaveLength(1), { timeout: 2000 });

    press("import");
    await screen.findByTestId("language-gate");
    await settled();

    expect(detections).toHaveLength(1);
    expect(detections[0]!.signal.aborted).toBe(false);
    await answer(guess("ja"));
    await screen.findByTestId("importing");
    expect(jobs).toEqual([{ source_lang: "ja", target_lang: "zh-TW", term_lists: NO_TERMS }]);
  });

  it("does not wait when the language was already heard for the typed path", async () => {
    await home();
    fireEvent.change(screen.getByTestId("video-path"), { target: { value: NEW } });
    await waitFor(() => expect(detections).toHaveLength(1), { timeout: 2000 });
    await answer(guess("ja"));
    expect(picker().value).toBe("ja");

    press("import");

    await screen.findByTestId("importing");
    expect(jobs).toEqual([{ source_lang: "ja", target_lang: "zh-TW", term_lists: NO_TERMS }]);
    expect(detections).toHaveLength(1);
  });
});

describe("a language the person picked by hand", () => {
  async function pickedEnglish() {
    await home();
    pick("en");
    importPath(NEW);
    await screen.findByTestId("language-gate");
  }

  it("is asked about once when the video clearly sounds like another, and can be kept", async () => {
    await pickedEnglish();
    await answer(guess("ja"));

    const gate = screen.getByTestId("language-gate");
    expect(gate.getAttribute("data-phase")).toBe("differs");
    expect(gate.textContent).toContain("這部影片聽起來是日文，目前選的是英文");
    expect(jobs).toEqual([]);

    press("language-gate-extra");

    await screen.findByTestId("importing");
    expect(jobs).toEqual([{ source_lang: "en", target_lang: "zh-TW", term_lists: NO_TERMS }]);
  });

  it("can be changed to the language heard", async () => {
    await pickedEnglish();
    await answer(guess("ja"));

    press("language-gate-confirm");

    await screen.findByTestId("importing");
    expect(jobs).toEqual([{ source_lang: "ja", target_lang: "zh-TW", term_lists: NO_TERMS }]);
  });

  it.each([
    ["agrees", guess("en"), 200],
    ["is not clear", guess("ja", { sure: false, confidence: 0.6 }), 200],
    ["is refused", {}, 503],
  ])("is used without a question when the detection %s", async (_what, body, status) => {
    await pickedEnglish();

    await answer(body, status);

    await screen.findByTestId("importing");
    expect(jobs).toEqual([{ source_lang: "en", target_lang: "zh-TW", term_lists: NO_TERMS }]);
  });

  it("can start without waiting for the detection", async () => {
    await pickedEnglish();

    press("language-gate-extra");

    await screen.findByTestId("importing");
    expect(jobs).toEqual([{ source_lang: "en", target_lang: "zh-TW", term_lists: NO_TERMS }]);
  });

  it("holds for one new video only", async () => {
    await pickedEnglish();
    await answer(guess("en"));
    await screen.findByTestId("importing");

    act(() => drop(["C:/invented/another.mp4"]));
    await screen.findByTestId("language-gate");
    await answer({}, 503);

    expect(screen.getByTestId("language-gate").getAttribute("data-phase")).toBe("asking");
    expect(jobs).toHaveLength(1);
  });
});

describe("a run that was started before this window asked", () => {
  const job = { active_job: "j7", active_job_kind: "run", active_job_source: "ja", active_job_target: "en" };

  it("is followed when the window loads while it runs", async () => {
    [listedRunning, running] = [NEW, job];

    render(<App />);

    expect((await screen.findByTestId("importing-source")).textContent).toBe("影片語言：日文，字幕：English");
    expect(jobs).toEqual([]);
  });

  it("is not followed once the person has asked for something else", async () => {
    [listedRunning, running] = [NEW, job];
    holdProjects = [NEW];
    await home();

    await waitFor(() => expect(slow.has(NEW)).toBe(true));
    act(() => drop(["C:/invented/another.mp4"]));
    await screen.findByTestId("language-gate");

    await act(async () => slow.get(NEW)!(true));
    await settled();

    expect(screen.queryByTestId("importing-source")).toBeNull();
  });

  it("names the languages of the job, not the ones the project still records", async () => {
    running = { active_job: "j7", active_job_kind: "run", active_job_source: "ja", active_job_target: "en" };
    await home();

    importPath(NEW);

    expect((await screen.findByTestId("importing-source")).textContent).toBe("影片語言：日文，字幕：English");
    expect(jobs).toEqual([]);
  });
});

describe("a video that is already processed", () => {
  it.each([
    ["typed into the toolbar", () => importPath(DONE)],
    ["dropped on the window", () => act(() => drop([DONE]))],
  ])("opens when %s, without asking or waiting", async (_how, start) => {
    await home();

    start();

    await screen.findByTestId("side-panel");
    expect(screen.queryByTestId("language-gate")).toBeNull();
    expect(jobs).toEqual([]);
    expect(detections.filter((d) => !d.signal.aborted)).toEqual([]);
  });

  it("keeps the hand pick for the next new video", async () => {
    await home();
    pick("en");
    importPath(DONE);
    await screen.findByTestId("side-panel");

    expect(picker().value).toBe("en");
  });
});

describe("the language a new import will use", () => {
  it("is shown on the home screen and in the player, and is not English before anything is heard", async () => {
    await home();
    expect(picker().value).toBe("");
    expect(picker().selectedOptions[0]!.textContent).toBe("自動");
    cleanup();

    await player();

    expect(picker().value).toBe("");
    expect(screen.getByTestId("source-bar").textContent).toContain("新匯入的影片語言");
  });

  it("follows what was heard for a path typed in the player", async () => {
    await player();
    fireEvent.change(screen.getByTestId("video-path"), { target: { value: NEW } });
    await waitFor(() => expect(detections).toHaveLength(1), { timeout: 2000 });

    await answer(guess("ja"));

    expect(picker().value).toBe("ja");
    expect(screen.getByTestId("detect-note").textContent).toContain("偵測到：日文");
  });

  it("does not stay on the guess of another video", async () => {
    await home();
    fireEvent.change(screen.getByTestId("video-path"), { target: { value: NEW } });
    await waitFor(() => expect(detections).toHaveLength(1), { timeout: 2000 });
    await answer(guess("ja"));
    expect(picker().value).toBe("ja");

    fireEvent.change(screen.getByTestId("video-path"), { target: { value: "C:/invented/another.mp4" } });

    expect(picker().value).toBe("");
  });
});

const gate = () => screen.queryByTestId("language-gate");
const tab = (shiftKey: boolean) => fireEvent.keyDown(document.activeElement!, { key: "Tab", shiftKey });

describe("the question about the language", () => {
  async function asked() {
    await home();
    importPath(NEW);
    await answer({}, 503);
    await screen.findByTestId("gate-lang-ja");
  }

  it.each([
    ["no language chosen yet", () => undefined],
    ["one chosen", () => press("gate-lang-ja")],
  ])("keeps Shift+Tab inside from any of its choices, with %s", async (_what, choose) => {
    await asked();
    choose();
    screen.getByTestId("gate-lang-ja").focus();

    const moved = !tab(true);

    expect(moved).toBe(true);
    expect(gate()!.contains(document.activeElement)).toBe(true);
    expect(document.activeElement?.tagName).toBe("BUTTON");
  });

  it("goes from the last button to the chosen language, not the first one", async () => {
    await asked();
    press("gate-lang-ja");
    screen.getByTestId("language-gate-confirm").focus();

    tab(false);

    expect(document.activeElement).toBe(screen.getByTestId("gate-lang-ja"));
  });

  it("stays when an import it replaced fails afterwards", async () => {
    holdProjects = [DONE];
    await home();
    act(() => drop([DONE]));
    await waitFor(() => expect(slow.has(DONE)).toBe(true));
    act(() => drop([NEW]));
    await screen.findByTestId("language-gate");

    await act(async () => slow.get(DONE)!());
    await settled();

    expect(gate()).not.toBeNull();
    expect(screen.queryByText(/cannot open it/)).toBeNull();
  });

  it("says that the video it was about is not imported when another takes its place", async () => {
    await home();
    act(() => drop([NEW]));
    await screen.findByTestId("language-gate");

    act(() => drop(["C:/invented/another.mp4"]));

    expect(await screen.findByText(tZhTW("gate.replaced", { video: "new.mp4" }))).toBeTruthy();
  });
});

describe("the switch that keeps the characters", () => {
  it("does not apply to a video when it was out of sight", async () => {
    await home();
    pick("zh");
    press("keep-script");
    pick("");
    importPath(NEW);

    await answer(guess("zh"));

    await screen.findByTestId("importing");
    expect(jobs).toEqual([{ source_lang: "zh", target_lang: "en", term_lists: NO_TERMS }]);
  });

  it("is offered when the question can change the video to Chinese", async () => {
    await home();
    pick("en");
    importPath(NEW);
    await answer(guess("zh"));
    expect(gate()!.getAttribute("data-phase")).toBe("differs");

    press("keep-script");
    press("language-gate-confirm");

    await screen.findByTestId("importing");
    expect(jobs).toEqual([{ source_lang: "zh", target_lang: "en", keep_script: true, term_lists: NO_TERMS }]);
  });
});
