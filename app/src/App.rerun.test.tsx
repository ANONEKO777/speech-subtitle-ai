// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type Batch, type BatchItem, EMPTY_BATCH } from "./batch/model";
import { tZhTW } from "./i18n";
import { QUEUE_KEY } from "./player/queue";

/**
 * Running speech recognition again, putting the previous subtitles back and the notice about an earlier
 * recognition, through the whole window: what the person sees and what is sent to the backend.
 */

const backend = { port: 1, token: "t" };
let batch: Batch = EMPTY_BATCH;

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
    { code: "zh-TW", name: "Traditional Chinese", native_name: "繁體中文", quality: "stable" },
    { code: "en", name: "English", native_name: "English", quality: "stable" },
  ],
  sources: [
    { code: "ja", available: true, targets: [target("zh-TW", "Traditional Chinese"), target("en", "English")] },
    { code: "zh", available: true, default_target: "en", targets: [target("en", "English")] },
  ],
};

interface Fake {
  exists: boolean;
  job: { id: string; kind: string } | null;
  recognition: { revision: number; current: number; older: boolean; dismissed: number };
  previous: Record<string, unknown> | null;
  rerun: Record<string, unknown> | null;
  /** The translated line the project holds now. */
  line: string;
  llm: Record<string, unknown>;
  /** The languages with finished subtitles. */
  langs: string[];
  /** Video languages this computer cannot process now. */
  unavailable: string[];
  /** A second video in the library, with the job that recognizes it again, if any. */
  second: { job: string | null } | null;
}
let fake: Fake;
/** The requests that change something. */
let sent: { method: string; path: string; body: unknown }[];
let refuse: Record<string, { status: number; body: unknown }>;
/** Requests that fail one time. */
let failOnce: Map<string, { status: number; body: unknown }>;
/** Requests that never get an answer. */
let unanswered: Set<string>;
type Reply = { status: number; body: unknown } | "unreachable";
interface Hold {
  readonly match: (method: string, url: URL) => boolean;
  readonly parked: ((instead?: Reply) => void)[];
}
let holds: Hold[];

/** Keeps the answers to some requests back. The answer each one would have had is sent on release, or `instead`. */
function hold(match: Hold["match"]) {
  const held: Hold = { match, parked: [] };
  holds.push(held);
  return (instead?: Reply) =>
    act(async () => {
      holds = holds.filter((h) => h !== held);
      held.parked.splice(0).forEach((go) => go(instead));
    });
}
const asksFor = (method: string, path: string) => (m: string, url: URL) => m === method && url.pathname === path;
const asksForEnglishCues = (m: string, url: URL) => m === "GET" && url.pathname.endsWith("/subtitles") && url.searchParams.get("target_lang") === "en";

const BACKUP = { made_at_ms: 1_800_000_000_000, langs: ["zh-TW"], source_lang: "ja", keep_script: false };
const llm = (over: Record<string, unknown> = {}) => ({ source: "builtin", ollama_url: "http://127.0.0.1:11434", ollama_model: "", cloud_url: "", cloud_model: "", cloud_consent: false, api_key_set: false, api_key_address: "", ...over });

const done = { translate: { status: "done" } };
const project = () => ({
  id: "p1",
  video_path: "C:/invented/talk.mp4",
  active_job: fake.job?.id ?? null,
  active_job_kind: fake.job?.kind ?? null,
  active_lang: "zh-TW",
  source_lang: "ja",
  keep_script: false,
  steps: done,
  languages: Object.fromEntries(fake.langs.map((code) => [code, done])),
  failed_cues: {},
  recognition: fake.recognition,
  previous: fake.previous,
  rerun: fake.job ? null : fake.rerun,
});

const plan = (query: URLSearchParams) =>
  query.get("source_lang") === "zh"
    ? { targets: ["en"], dropped: ["zh-TW"], added: ["en"] }
    : { targets: ["zh-TW"], dropped: [], added: [] };

function answer(method: string, url: URL, body: unknown): { status: number; body: unknown } {
  const opensSecond = method === "POST" && url.pathname === "/api/projects" && (body as { video_path?: string } | null)?.video_path === "C:/invented/other.mp4";
  if (opensSecond || url.pathname.startsWith("/api/projects/p2")) {
    const reply = answer(method === "POST" && opensSecond ? "GET" : method, new URL(opensSecond ? "/api/projects/p1" : url.pathname.replace("/p2", "/p1") + url.search, url), body);
    return url.pathname === "/api/projects/p2" || opensSecond ? { ...reply, body: { ...(reply.body as object), id: "p2", video_path: "C:/invented/other.mp4" } } : reply;
  }
  const path = url.pathname;
  const refused = refuse[`${method} ${path}`];
  if (refused) return refused;
  const ok = (value: unknown) => ({ status: 200, body: value });
  if (path === "/api/languages")
    return ok({ ...languages, sources: languages.sources.map((s) => (fake.unavailable.includes(s.code) ? { ...s, available: false, reason: "model_missing" } : s)) });
  if (path === "/api/problems") return ok({ problems: [] });
  if (path === "/api/settings") return ok({ ui_language: "zh-TW", llm: fake.llm, cloud_consent_text: "", problem: null, storage: { user_data: "u", models_dir: "m", custom_models_dir: null } });
  if (path === "/api/projects" && method === "POST") return ok(project());
  if (path === "/api/projects") {
    const older = fake.recognition.older && fake.recognition.dismissed < fake.recognition.current;
    const rerunJob = fake.job?.kind === "rerecognize" ? fake.job.id : null;
    const item = { id: "p1", video_path: "C:/invented/talk.mp4", title: "talk", exists: fake.exists, langs: fake.langs, source_lang: "ja", older_recognition: older, duration_s: 60, position_s: 0, opened_at_ms: 0, rerun_job: rerunJob };
    const other = fake.second && { ...item, id: "p2", video_path: "C:/invented/other.mp4", title: "other", rerun_job: fake.second.job };
    return ok({ projects: other ? [item, other] : [item], unfinished: [] });
  }
  if (path === "/api/projects/p1") return ok(project());
  if (path === "/api/projects/p1/subtitles" && method === "PUT") {
    /* a saved edit holds back a rerun that was ready to replace the subtitles */
    if (fake.rerun) fake.rerun = { ...fake.rerun, state: "stopped", step: null };
    return ok({});
  }
  if (path === "/api/projects/p1/subtitles") return ok({ cues: [{ id: 1, start_ms: 0, end_ms: 1000, src: "こんにちは。", lang: "ja", zh: fake.line }] });
  if (path === "/api/projects/p1/edits") return ok({ ids: [] });
  if (path === "/api/projects/p1/summary") return { status: 409, body: { detail: "none" } };
  if (path === "/api/projects/p1/playback") {
    if ((body as { dismiss_recognition?: boolean } | null)?.dismiss_recognition) fake.recognition = { ...fake.recognition, dismissed: fake.recognition.current };
    return ok({ position_s: 0, duration_s: 60, offset_ms: 0 });
  }
  if (path === "/api/projects/p1/rerecognize" && method === "GET")
    return fake.job ? { status: 409, body: { detail: `job ${fake.job.id} is already running on this project` } } : ok(plan(url.searchParams));
  if (path === "/api/projects/p1/rerecognize") {
    fake.job = { id: "j1", kind: "rerecognize" };
    return ok({ id: "j1" });
  }
  if (path === "/api/projects/p1/previous/restore") {
    fake.line = "舊的字幕";
    return ok(project());
  }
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
/** The window opens the stream in a passive effect, which can run after the progress it shows is on screen. */
const followed = () => waitFor(stream);
const emit = (name: string, data: unknown = {}) => act(async () => stream().emit(name, data));

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("vst.wizard.skipped", "1");
  batch = EMPTY_BATCH;
  sent = [];
  refuse = {};
  unanswered = new Set();
  failOnce = new Map();
  holds = [];
  Events.all = [];
  fake = { exists: true, job: null, recognition: { revision: 0, current: 1, older: true, dismissed: 0 }, previous: null, rerun: null, line: "你好。", llm: llm(), langs: ["zh-TW"], unavailable: [], second: null };
  vi.stubGlobal("EventSource", Events);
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
      const method = init?.method ?? "GET";
      const body: unknown = typeof init?.body === "string" ? JSON.parse(init.body) : null;
      const at = new URL(url);
      const playbackNoise = at.pathname.endsWith("/playback") && !(body as { dismiss_recognition?: boolean } | null)?.dismiss_recognition;
      if (method !== "GET" && at.pathname !== "/api/projects" && !playbackNoise) sent.push({ method, path: at.pathname, body });
      if (unanswered.has(`${method} ${at.pathname}`)) return new Promise<Response>(() => undefined);
      const key = `${method} ${at.pathname}`;
      const failed = failOnce.get(key);
      failOnce.delete(key);
      const reply: Reply = failed ?? answer(method, at, body);
      const response = (r: Reply) => {
        if (r === "unreachable") throw new TypeError("Failed to fetch");
        return new Response(JSON.stringify(r.body), { status: r.status });
      };
      const held = holds.find((h) => h.match(method, at));
      if (held) return new Promise<Response>((resolve) => held.parked.push((instead) => resolve(Promise.resolve().then(() => response(instead ?? reply)))));
      return Promise.resolve().then(() => response(reply));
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

/** Long enough after a question changed for a click to count as an answer to the new one. */
const readIt = () => act(() => new Promise<void>((resolve) => setTimeout(resolve, 700)));
const find = (id: string) => screen.findByTestId(id);
const get = (id: string) => screen.getByTestId(id) as HTMLButtonElement;
const there = (id: string) => screen.queryByTestId(id) !== null;
const click = (id: string) => fireEvent.click(get(id));
const line = () => get("cue-1").textContent ?? "";

async function home() {
  render(<App />);
  await find("lib-rerecognize-p1");
}
async function player() {
  await home();
  click("lib-play-p1");
  await find("rerecognize");
}
async function asked(from = "rerecognize") {
  click(from);
  await find("rerun-facts");
}
async function askedPutBack() {
  click("put-back");
  await find("put-back-langs");
}
async function started() {
  await player();
  await asked();
  click("rerun-dialog-confirm");
  await find("rerun-progress");
  await followed();
}

const batchWorkingOnIt: BatchItem = {
  id: "i1",
  videoPath: "C:/invented/talk.mp4",
  projectId: "p1",
  lang: "en",
  sourceLang: "ja",
  state: "running",
  position: 0,
  step: "translate",
  progress: 0.5,
  etaS: null,
  attempts: 0,
  error: null,
  audioS: null,
};

describe("the notice about an earlier recognition", () => {
  it("marks the video in the library and in the player", async () => {
    await home();
    expect(get("lib-older-p1").textContent).toBe(tZhTW("rerun.chip"));
    click("lib-play-p1");
    expect((await find("older-banner")).textContent).toContain(tZhTW("rerun.older.text"));
  });

  it.each([
    ["words of the current recognition", { revision: 1, current: 1, older: false, dismissed: 0 }],
    ["a notice dismissed for this revision", { revision: 0, current: 1, older: true, dismissed: 1 }],
  ])("says nothing for %s", async (_, recognition) => {
    fake.recognition = recognition;
    await player();
    expect(there("older-banner")).toBe(false);
    expect(there("lib-older-p1")).toBe(false);
  });

  it("is dismissed for this video, in both places", async () => {
    await player();
    click("older-dismiss");
    await waitFor(() => expect(there("older-banner")).toBe(false));
    expect(sent).toEqual([{ method: "PUT", path: "/api/projects/p1/playback", body: { opened: false, dismiss_recognition: true } }]);
    click("home");
    await find("lib-rerecognize-p1");
    expect(there("lib-older-p1")).toBe(false);
  });
});

describe("asking before recognition runs again", () => {
  it("says what happens, starts with the focus on Cancel and sends nothing when cancelled", async () => {
    await home();
    await asked("lib-rerecognize-p1");
    const dialog = get("rerun-dialog").textContent ?? "";
    for (const key of ["rerun.dialog.differ", "rerun.dialog.edits", "rerun.dialog.keep"] as const) expect(dialog).toContain(tZhTW(key));
    expect(dialog).toContain("talk.mp4");
    expect(get("rerun-what").textContent).toBe(tZhTW("rerun.dialog.what", { langs: "繁體中文" }));
    expect(document.activeElement).toBe(get("rerun-dialog-cancel"));
    expect(there("rerun-has-backup")).toBe(false);
    expect(there("rerun-cloud")).toBe(false);
    click("rerun-dialog-cancel");
    expect(there("rerun-dialog")).toBe(false);
    expect(sent).toEqual([]);
  });

  it("closes on Escape and sends nothing", async () => {
    await player();
    await asked();
    fireEvent.keyDown(get("rerun-dialog-cancel"), { key: "Escape" });
    expect(there("rerun-dialog")).toBe(false);
    expect(sent).toEqual([]);
  });

  it("warns that the one backup is deleted for good", async () => {
    fake.previous = BACKUP;
    await player();
    await asked();
    expect(get("rerun-has-backup").textContent).toContain("永久刪除");
    expect(there("rerun-backup-only")).toBe(false);
  });

  it("names the languages that only the backup has", async () => {
    fake.previous = { ...BACKUP, langs: ["zh-TW", "en"] };
    await player();
    await asked();
    expect(get("rerun-backup-only").textContent).toBe(tZhTW("rerun.dialog.backupOnly", { langs: "English" }));
    /* the note lays its children side by side, so both sentences belong to one of them */
    expect(get("rerun-has-backup").childNodes).toHaveLength(1);
  });

  it.each([
    ["a cloud service", llm({ source: "cloud", cloud_url: "https://api.example.com/v1" }), "https://api.example.com/v1"],
    ["Ollama on another computer", llm({ source: "ollama", ollama_url: "http://192.168.1.9:11434" }), "http://192.168.1.9:11434"],
  ])("names where the subtitles are sent for %s", async (_, saved, address) => {
    fake.llm = saved;
    await player();
    await asked();
    expect(get("rerun-cloud").textContent).toBe(tZhTW("rerun.dialog.cloud", { address }));
  });

  it("names the dropped and added languages of another video language before the confirm, and sends that choice", async () => {
    await player();
    await asked();
    fireEvent.change(get("rerun-source"), { target: { value: "zh" } });
    await find("rerun-dropped");
    expect(get("rerun-dropped").textContent).toContain("繁體中文");
    expect(get("rerun-added").textContent).toContain("English");
    expect(there("rerun-source-change")).toBe(true);
    expect(sent).toEqual([]);
    fireEvent.click(get("keep-script"));
    await find("rerun-facts");
    click("rerun-dialog-confirm");
    await find("rerun-progress");
    expect(sent).toEqual([{ method: "POST", path: "/api/projects/p1/rerecognize", body: { source_lang: "zh", keep_script: true } }]);
  });

  it("shows the backend's refusal and starts nothing", async () => {
    refuse["POST /api/projects/p1/rerecognize"] = {
      status: 507,
      body: { detail: "no room", notices: [{ code: "rerun.noSpace", params: { needed: "120", free: "5" }, message: "no room" }] },
    };
    await player();
    await asked();
    click("rerun-dialog-confirm");
    expect((await find("rerun-refusal")).textContent).toBe(tZhTW("notice.rerun.noSpace", { needed: "120", free: "5" }));
    expect(there("rerun-progress")).toBe(false);
  });

  it("says that the video is busy when the backend refuses without a reason of its own", async () => {
    refuse["POST /api/projects/p1/rerecognize"] = { status: 409, body: { detail: "job j9 is already running on this project" } };
    await player();
    await asked();
    click("rerun-dialog-confirm");
    expect((await find("rerun-refusal")).textContent).toBe(tZhTW("errors.jobRunning"));
  });

  it.each([
    ["the video file is missing", () => (fake.exists = false), tZhTW("player.lib.missing")],
    ["the batch is processing it", () => (batch = { ...EMPTY_BATCH, items: [batchWorkingOnIt] }), tZhTW("rerun.busyBatch")],
  ])("is not offered while %s", async (_, set, reason) => {
    set();
    await home();
    expect(get("lib-rerecognize-p1").disabled).toBe(true);
    expect(get("lib-rerecognize-p1").title).toBe(reason);
  });
});

describe("while recognition runs again", () => {
  it("allows no change while it still waits for other work", async () => {
    await started();
    expect(get("rerun-step").textContent).toBe(tZhTW("rerun.progress.waiting"));
    fireEvent.doubleClick(get("cue-1").querySelector("button")!);
    expect(there("cue-editor")).toBe(false);
    expect(get("add-target").disabled).toBe(true);
  });

  it("keeps the current subtitles on screen, shows how far it is and allows no change to them", async () => {
    await started();
    expect(line()).toContain("你好。");
    await emit("progress", { step: "asr", fraction: 0.5, overall: 0.1, lang: "zh-TW", part: 1, parts: 2 });
    expect(get("rerun-step").textContent).toBe(tZhTW("progress.step.asr"));
    expect(get("rerun-percent").textContent).toBe("10%");
    await emit("progress", { step: "translate", fraction: 0.5, overall: 0.6, lang: "zh-TW", part: 2, parts: 2 });
    expect(get("rerun-step").textContent).toBe(tZhTW("rerun.progress.translating", { lang: "繁體中文", part: 2, parts: 2 }));

    expect(get("rerecognize").disabled).toBe(true);
    expect(get("add-target").disabled).toBe(true);
    expect(get("undo").disabled).toBe(true);
    fireEvent.doubleClick(get("cue-1").querySelector("button")!);
    expect(there("cue-editor")).toBe(false);
    expect(get("side-status").textContent).toBe(tZhTW("rerun.locked"));
    expect(there("older-banner")).toBe(false);
  });

  it("reads the project again when it ends, and offers to put the previous subtitles back", async () => {
    await started();
    fake = { ...fake, job: null, line: "新的字幕", previous: BACKUP, recognition: { revision: 1, current: 1, older: false, dismissed: 0 } };
    await emit("done", { report: {} });
    await waitFor(() => expect(line()).toContain("新的字幕"));
    await waitFor(() => expect(there("rerun-progress")).toBe(false));
    await waitFor(() => expect(get("side-status").textContent).toBe(tZhTW("rerun.done")));
    expect(there("backup-line")).toBe(true);
    expect(there("older-banner")).toBe(false);
    fireEvent.doubleClick(get("cue-1").querySelector("button")!);
    expect(there("cue-editor")).toBe(true);
  });

  it.each(["GET /api/projects/p1", "GET /api/projects/p1/subtitles"])("reads again after opening the project when %s fails once at the end", async (request) => {
    await started();
    fake = { ...fake, job: null, line: "新的字幕", previous: BACKUP };
    failOnce.set(request, { status: 404, body: { detail: "gone" } });
    const opened = () => vi.mocked(fetch).mock.calls.filter(([url, init]) => String(url).endsWith("/api/projects") && init?.method === "POST").length;
    const times = opened();
    await emit("done", { report: {} });
    await waitFor(() => expect(line()).toContain("新的字幕"));
    expect(opened()).toBe(times + 1);
    expect(there("error")).toBe(false);
  });

  it("is followed from the home screen too, and says when it ends", async () => {
    await started();
    click("home");
    await find("lib-rerunning-p1");
    expect(get("lib-rerecognize-p1").title).toBe(tZhTW("rerun.busyThis"));
    await emit("progress", { step: "asr", fraction: 1, overall: 0.4 });
    expect(get("lib-rerunning-p1").textContent).toBe(tZhTW("rerun.chipRunning", { percent: 40 }));
    fake.job = null;
    await emit("done", { report: {} });
    expect((await find("toast-text")).textContent).toBe(tZhTW("rerun.toast", { video: "talk.mp4", message: tZhTW("rerun.done") }));
    await waitFor(() => expect(there("lib-rerunning-p1")).toBe(false));
  });

  it("plays the video again with the progress when it is reopened, not the import screen", async () => {
    fake.job = { id: "j1", kind: "rerecognize" };
    await home();
    click("lib-play-p1");
    await find("rerun-progress");
    expect(there("importing")).toBe(false);
    expect(there("video")).toBe(true);
    expect(sent).toEqual([]);
  });

  it("cancels on request and says that nothing changed", async () => {
    await started();
    sent = [];
    click("rerun-cancel");
    expect(get("rerun-cancel").disabled).toBe(true);
    expect(sent).toEqual([{ method: "POST", path: "/api/jobs/j1/cancel", body: null }]);
    fake.job = null;
    await emit("cancelled");
    await waitFor(() => expect(there("rerun-progress")).toBe(false));
    await waitFor(() => expect(get("side-status").textContent).toBe(tZhTW("rerun.cancelled")));
    expect(line()).toContain("你好。");
  });

  it("says why it failed and offers to continue with the same settings", async () => {
    await started();
    fake = { ...fake, job: null, rerun: { state: "stopped", step: "translate", source_lang: "zh", keep_script: true } };
    await emit("failed", { error: "the server went away" });
    expect((await find("rerun-stopped")).textContent).toContain(tZhTW("rerun.stopped.at", { step: tZhTW("rerun.step.translate") }));
    await waitFor(() => expect(get("side-status").textContent).toBe(tZhTW("rerun.failed", { reason: "the server went away" })));
    sent = [];
    await asked("rerun-continue");
    expect((get("rerun-source") as unknown as HTMLSelectElement).value).toBe("zh");
    expect(get("rerun-pending").textContent).toBe(tZhTW("rerun.dialog.resume"));
    fireEvent.change(get("rerun-source"), { target: { value: "ja" } });
    await waitFor(() => expect(get("rerun-pending").textContent).toBe(tZhTW("rerun.dialog.restart")));
    fireEvent.change(get("rerun-source"), { target: { value: "zh" } });
    await waitFor(() => expect(get("rerun-pending").textContent).toBe(tZhTW("rerun.dialog.resume")));
    click("rerun-dialog-confirm");
    await find("rerun-progress");
    expect(sent).toEqual([{ method: "POST", path: "/api/projects/p1/rerecognize", body: { source_lang: "zh", keep_script: true } }]);
  });

  it("leaves no cue editable when the connection to the backend is lost", async () => {
    await started();
    await act(async () => stream().onerror?.());
    expect((await find("error")).textContent).toContain(tZhTW("errors.backendLost"));
    expect(there("cue-list")).toBe(false);
    click("error-close");
    await find("lib-play-p1");
    await act(async () => undefined);
    /* the list still names the job, and a stream that keeps failing must not be opened again by itself */
    expect(there("lib-rerunning-p1")).toBe(false);
    click("lib-play-p1");
    await find("rerun-progress");
  });
});

describe("new subtitles that are ready and not yet in place", () => {
  beforeEach(() => {
    fake.rerun = { state: "ready", step: null, source_lang: "ja", keep_script: false };
  });

  it("says that the next start puts them in, and what stops that", async () => {
    await player();
    expect(get("rerun-stopped").dataset["state"]).toBe("ready");
    expect(get("rerun-stopped").textContent).toContain(tZhTW("rerun.ready.text"));
    await asked("rerun-continue");
    expect(get("rerun-pending").textContent).toBe(tZhTW("rerun.dialog.ready"));
  });

  it("says that they wait, once an edit is saved", async () => {
    await player();
    fireEvent.doubleClick(get("cue-1").querySelector("button")!);
    fireEvent.change(get("edit-text"), { target: { value: "手改" } });
    fireEvent.keyDown(get("edit-text"), { key: "Enter" });
    await waitFor(() => expect(get("rerun-stopped").dataset["state"]).toBe("stopped"));
    expect(get("rerun-stopped").textContent).toContain(tZhTW("rerun.stopped.plain"));
  });
});

describe("putting the previous subtitles back", () => {
  beforeEach(() => {
    fake.previous = BACKUP;
    fake.line = "新的字幕";
  });

  it("asks first, and sends nothing when cancelled", async () => {
    await player();
    click("put-back");
    expect(document.activeElement).toBe(get("put-back-dialog-cancel"));
    expect((await find("put-back-langs")).textContent).toBe(tZhTW("rerun.putBack.langs", { langs: "繁體中文" }));
    click("put-back-dialog-cancel");
    expect(there("put-back-dialog")).toBe(false);
    expect(sent).toEqual([]);
  });

  it("names the backup it saw, then shows what came back", async () => {
    await player();
    await askedPutBack();
    click("put-back-dialog-confirm");
    await waitFor(() => expect(there("put-back-dialog")).toBe(false));
    expect(sent).toEqual([{ method: "POST", path: "/api/projects/p1/previous/restore", body: { made_at_ms: BACKUP.made_at_ms } }]);
    expect(line()).toContain("舊的字幕");
    await waitFor(() => expect(get("side-status").textContent).toBe(tZhTW("rerun.putBack.done")));
  });

  it("holds the focus while it works, so no shortcut reaches the player behind it", async () => {
    unanswered.add("POST /api/projects/p1/previous/restore");
    await player();
    await askedPutBack();
    click("put-back-dialog-confirm");
    await waitFor(() => expect(document.activeElement).toBe(get("put-back-dialog")));
    expect(get("put-back-dialog-cancel").disabled).toBe(true);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(there("put-back-dialog")).toBe(true);
  });

  it("says why a refusal changed nothing, and does not send it again", async () => {
    refuse["POST /api/projects/p1/previous/restore"] = {
      status: 409,
      body: { detail: "changed", notices: [{ code: "rerun.backupChanged", params: {}, message: "changed" }] },
    };
    await player();
    await askedPutBack();
    click("put-back-dialog-confirm");
    expect((await find("put-back-refusal")).textContent).toBe(tZhTW("notice.rerun.backupChanged"));
    expect(get("put-back-dialog-confirm").disabled).toBe(true);
    expect(line()).toContain("新的字幕");
  });

  it("is not offered while the batch processes the video", async () => {
    batch = { ...EMPTY_BATCH, items: [batchWorkingOnIt] };
    await player();
    expect(get("put-back").disabled).toBe(true);
  });
});

const rerunSent = () => sent.filter((r) => r.path.endsWith("/rerecognize"));
const choose = (lang: string) => fireEvent.change(get("rerun-source"), { target: { value: lang } });

describe("a question left open while the project changes", () => {
  it("warns about a backup made after the dialog opened, once the choice is read again", async () => {
    await player();
    await asked();
    expect(there("rerun-has-backup")).toBe(false);
    fake.previous = BACKUP;
    choose("zh");
    await find("rerun-dropped");
    choose("ja");
    await waitFor(() => expect(there("rerun-has-backup")).toBe(true));
  });

  it("offers no confirm while a job it does not know of holds the video, and warns once that job has ended", async () => {
    await player();
    await asked();
    fake.job = { id: "j9", kind: "rerecognize" };
    choose("zh");
    expect((await find("rerun-refusal")).textContent).toBe(tZhTW("errors.jobRunning"));
    expect(get("rerun-dialog-confirm").disabled).toBe(true);
    fake = { ...fake, job: null, previous: BACKUP };
    choose("ja");
    await waitFor(() => expect(there("rerun-has-backup")).toBe(true));
  });

  it("warns about a backup that appears between the read of the plan and the read of the project", async () => {
    await player();
    const release = hold(asksFor("GET", "/api/projects/p1/rerecognize"));
    click("rerecognize");
    await act(async () => undefined);
    fake.previous = BACKUP;
    await release();
    await find("rerun-facts");
    expect(there("rerun-has-backup")).toBe(true);
  });

  it("offers no confirm when a job takes the video between the two reads", async () => {
    await player();
    const release = hold(asksFor("GET", "/api/projects/p1/rerecognize"));
    click("rerecognize");
    await act(async () => undefined);
    fake.job = { id: "j9", kind: "rerecognize" };
    await release();
    expect((await find("rerun-refusal")).textContent).toBe(tZhTW("errors.jobRunning"));
    expect(there("rerun-facts")).toBe(false);
    expect(get("rerun-dialog-confirm").disabled).toBe(true);
  });

  it("offers no put back while a job holds the video", async () => {
    fake.previous = BACKUP;
    await player();
    fake.job = { id: "j9", kind: "translate" };
    click("put-back");
    expect((await find("put-back-refusal")).textContent).toBe(tZhTW("errors.jobRunning"));
    expect(get("put-back-dialog-confirm").disabled).toBe(true);
  });

  it("sends nothing when what it said no longer holds at the confirm, and asks again", async () => {
    await player();
    await asked();
    fake.previous = BACKUP;
    click("rerun-dialog-confirm");
    expect((await find("rerun-changed")).textContent).toBe(tZhTW("rerun.dialog.changed"));
    expect(there("rerun-has-backup")).toBe(true);
    expect(sent).toEqual([]);
    await readIt();
    click("rerun-dialog-confirm");
    await find("rerun-progress");
    expect(rerunSent()).toHaveLength(1);
  });

  it("sends nothing when the translation now goes to another computer", async () => {
    await player();
    await asked();
    fake.llm = llm({ source: "cloud", cloud_url: "https://api.example.com/v1" });
    click("rerun-dialog-confirm");
    await find("rerun-changed");
    expect(there("rerun-cloud")).toBe(true);
    expect(sent).toEqual([]);
  });

  it("offers no confirm while the plan is not in", async () => {
    await player();
    const release = hold(asksFor("GET", "/api/projects/p1/rerecognize"));
    click("rerecognize");
    await find("rerun-loading");
    await act(async () => undefined);
    expect(get("rerun-dialog-confirm").disabled).toBe(true);
    await release();
    await find("rerun-facts");
    expect(get("rerun-dialog-confirm").disabled).toBe(false);
  });

  it("offers no confirm for a new choice until its plan and the project are both read", async () => {
    await player();
    await asked();
    const release = hold(asksFor("GET", "/api/projects/p1"));
    choose("zh");
    await act(async () => undefined);
    expect(there("rerun-facts")).toBe(false);
    expect(get("rerun-dialog-confirm").disabled).toBe(true);
    await release();
    await find("rerun-dropped");
    expect(get("rerun-dialog-confirm").disabled).toBe(false);
  });

  it("shows nothing of the earlier choice while the next plan is on its way", async () => {
    await player();
    await asked();
    const release = hold(asksFor("GET", "/api/projects/p1/rerecognize"));
    choose("zh");
    await act(async () => undefined);
    expect(there("rerun-facts")).toBe(false);
    expect(get("rerun-dialog-confirm").disabled).toBe(true);
    await release();
  });

  it("cannot confirm a video language that this computer cannot process now", async () => {
    fake.unavailable = ["zh"];
    fake.rerun = { state: "stopped", step: "translate", source_lang: "zh", keep_script: false };
    await player();
    await asked("rerun-continue");
    expect(get("rerun-dialog-confirm").disabled).toBe(true);
  });

  it("names the subtitle languages a put back hides as they are when it asks, not as they were when the video was opened", async () => {
    fake.previous = BACKUP;
    await player();
    fake.langs = ["zh-TW", "en"];
    await askedPutBack();
    expect(get("put-back-lost").textContent).toBe(tZhTW("rerun.putBack.lost", { langs: "English" }));
  });

  it("sends no put back when a language appeared after it asked, and asks again", async () => {
    fake.previous = BACKUP;
    await player();
    await askedPutBack();
    expect(there("put-back-lost")).toBe(false);
    fake.langs = ["zh-TW", "en"];
    click("put-back-dialog-confirm");
    expect((await find("put-back-changed")).textContent).toBe(tZhTW("rerun.dialog.changed"));
    expect(get("put-back-lost").textContent).toContain("English");
    expect(sent).toEqual([]);
    await readIt();
    click("put-back-dialog-confirm");
    await waitFor(() => expect(there("put-back-dialog")).toBe(false));
    expect(sent).toHaveLength(1);
  });

  it("offers no put back while the project is not read, or when the backup is gone", async () => {
    fake.previous = BACKUP;
    await player();
    const release = hold(asksFor("GET", "/api/projects/p1"));
    click("put-back");
    expect(get("put-back-dialog-confirm").disabled).toBe(true);
    fake.previous = null;
    await release({ status: 200, body: project() });
    expect((await find("put-back-refusal")).textContent).toBe(tZhTW("notice.rerun.noBackup"));
    expect(get("put-back-dialog-confirm").disabled).toBe(true);
  });

  it("words a put back that the backend refuses because a job holds the video, without the job id", async () => {
    fake.previous = BACKUP;
    refuse["POST /api/projects/p1/previous/restore"] = {
      status: 409,
      body: { detail: "job f10b5edc is using this project", notices: [{ code: "cues.jobUsing", params: { job: "f10b5edc" }, message: "job f10b5edc is using this project" }] },
    };
    await player();
    await askedPutBack();
    click("put-back-dialog-confirm");
    expect((await find("put-back-refusal")).textContent).toBe(tZhTW("errors.jobRunning"));
  });

  it("words a request that never reached the backend", async () => {
    fake.previous = BACKUP;
    await player();
    await askedPutBack();
    const release = hold(asksFor("POST", "/api/projects/p1/previous/restore"));
    click("put-back-dialog-confirm");
    await waitFor(() => expect(sent).toHaveLength(1));
    await release("unreachable");
    expect((await find("put-back-refusal")).textContent).toBe(tZhTW("rerun.noConnection"));
    expect(tZhTW("rerun.noConnection")).not.toMatch(/後端|程式/);
  });

  it("shows what is there now behind a put back that was refused", async () => {
    fake.previous = BACKUP;
    refuse["POST /api/projects/p1/previous/restore"] = { status: 409, body: { detail: "changed", notices: [{ code: "rerun.backupChanged", params: {}, message: "changed" }] } };
    await player();
    await askedPutBack();
    fake.line = "別處換過的字幕";
    click("put-back-dialog-confirm");
    await find("put-back-refusal");
    await waitFor(() => expect(line()).toContain("別處換過的字幕"));
  });
});

describe("late answers and subtitles that were replaced", () => {
  const replaced = () => (fake = { ...fake, job: null, line: "新的字幕", previous: BACKUP });
  const shownLang = () => (get("lang-select") as unknown as HTMLSelectElement).value;

  it.each([
    ["fails", { status: 500, body: { detail: "gone" } }],
    ["succeeds", undefined],
  ] as const)("keeps the new subtitles when an earlier language switch %s late", async (_, instead) => {
    fake.langs = ["zh-TW", "en"];
    await started();
    const release = hold(asksForEnglishCues);
    fireEvent.change(get("lang-select"), { target: { value: "en" } });
    replaced();
    await emit("done", { report: {} });
    await waitFor(() => expect(line()).toContain("新的字幕"));
    await release(instead);
    expect(line()).toContain("新的字幕");
    expect(shownLang()).toBe("zh-TW");
    expect(get("side-status").textContent).toBe(tZhTW("rerun.done"));
  });

  it("keeps what a put back brought when an earlier request to add a language fails late", async () => {
    fake.previous = BACKUP;
    fake.line = "新的字幕";
    await player();
    const release = hold(asksFor("POST", "/api/projects/p1/jobs"));
    click("add-target");
    click("add-target-en");
    await askedPutBack();
    click("put-back-dialog-confirm");
    await waitFor(() => expect(line()).toContain("舊的字幕"));
    await release({ status: 500, body: { detail: "gone" } });
    expect(line()).toContain("舊的字幕");
  });

  it("reads the project once more when the rerun ends while the video is being opened", async () => {
    await started();
    click("home");
    await find("lib-rerunning-p1");
    const release = hold(asksFor("GET", "/api/projects/p1/subtitles"));
    const before = { status: 200, body: { cues: [{ id: 1, start_ms: 0, end_ms: 1000, src: "こんにちは。", lang: "ja", zh: fake.line }] } };
    click("lib-play-p1");
    await act(async () => undefined);
    replaced();
    await emit("done", { report: {} });
    await release(before);
    await waitFor(() => expect(line()).toContain("新的字幕"));
    expect(there("rerun-progress")).toBe(false);
  });

  it("leaves no old cue editable when the new subtitles cannot be read", async () => {
    await started();
    refuse["GET /api/projects/p1/subtitles"] = { status: 500, body: { detail: "gone" } };
    replaced();
    await emit("done", { report: {} });
    await find("error");
    expect(there("cue-list")).toBe(false);
  });
});

describe("one rerun at a time, found again after the window reloads", () => {
  it("follows a rerun that is under way when the window starts, and offers no second one", async () => {
    fake.job = { id: "j1", kind: "rerecognize" };
    await home();
    await find("lib-rerunning-p1");
    expect(get("lib-rerecognize-p1").disabled).toBe(true);
    await followed();
    await emit("progress", { step: "asr", fraction: 1, overall: 0.4 });
    expect(get("lib-rerunning-p1").textContent).toBe(tZhTW("rerun.chipRunning", { percent: 40 }));
    fake.job = null;
    await emit("done", { report: {} });
    expect((await find("toast-text")).textContent).toBe(tZhTW("rerun.toast", { video: "talk.mp4", message: tZhTW("rerun.done") }));
    await waitFor(() => expect(there("lib-rerunning-p1")).toBe(false));
  });

  it("offers no rerun of another video while one runs", async () => {
    fake.second = { job: null };
    await started();
    click("home");
    await find("lib-rerecognize-p2");
    expect(get("lib-rerecognize-p2").disabled).toBe(true);
    expect(get("lib-rerecognize-p2").title).toBe(tZhTW("rerun.busyElsewhere"));
  });

  it("keeps put back off while the batch holds the video and another video is recognized again", async () => {
    fake.previous = BACKUP;
    fake.second = { job: "j2" };
    batch = { ...EMPTY_BATCH, items: [batchWorkingOnIt] };
    await home();
    await find("lib-rerunning-p2");
    click("lib-play-p1");
    await find("put-back");
    expect(get("put-back").disabled).toBe(true);
    expect(get("put-back").title).toBe(tZhTW("rerun.busyBatch"));
  });
});

describe("a question that cannot be answered by accident", () => {
  it.each([
    ["rerun-dialog", "rerun-changed", asked],
    ["put-back-dialog", "put-back-changed", askedPutBack],
  ])("takes no click that comes right after %s changed", async (dialog, changed, ask) => {
    fake.previous = BACKUP;
    await player();
    await ask();
    fake.previous = { ...BACKUP, made_at_ms: BACKUP.made_at_ms + 1000 };
    click(`${dialog}-confirm`);
    await find(changed);

    await act(async () => void click(`${dialog}-confirm`));

    expect(there(dialog)).toBe(true);
    expect(sent).toEqual([]);
  });

  it("follows a rerun whose start got no answer, once the dialog is closed", async () => {
    await player();
    await asked();
    const release = hold(asksFor("POST", "/api/projects/p1/rerecognize"));
    click("rerun-dialog-confirm");
    await waitFor(() => expect(sent).toHaveLength(1));
    await release("unreachable");
    await find("rerun-refusal");
    fake.line = "新的字幕";

    click("rerun-dialog-cancel");

    await find("rerun-progress");
    await waitFor(() => expect(line()).toContain("新的字幕"));
  });

  it("names the video of a put back, and closes it when the play queue moves on", async () => {
    localStorage.setItem(QUEUE_KEY, JSON.stringify({ ids: ["p1", "p2"], current: null }));
    fake.previous = BACKUP;
    fake.second = { job: null };
    await player();
    await askedPutBack();
    expect(get("put-back-dialog").textContent).toContain("talk.mp4");

    fireEvent.ended(get("video"));

    await waitFor(() => expect(there("put-back-dialog")).toBe(false));
    expect(sent).toEqual([]);
  });
});
