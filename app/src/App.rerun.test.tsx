// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type Batch, type BatchItem, EMPTY_BATCH } from "./batch/model";
import { tZhTW } from "./i18n";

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
}
let fake: Fake;
/** The requests that change something. */
let sent: { method: string; path: string; body: unknown }[];
let refuse: Record<string, { status: number; body: unknown }>;
/** Requests that fail one time. */
let failOnce: Map<string, { status: number; body: unknown }>;
/** Requests that never get an answer. */
let unanswered: Set<string>;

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
  languages: { "zh-TW": done },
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
  const path = url.pathname;
  const refused = refuse[`${method} ${path}`];
  if (refused) return refused;
  const ok = (value: unknown) => ({ status: 200, body: value });
  if (path === "/api/languages") return ok(languages);
  if (path === "/api/problems") return ok({ problems: [] });
  if (path === "/api/settings") return ok({ ui_language: "zh-TW", llm: fake.llm, cloud_consent_text: "", problem: null, storage: { user_data: "u", models_dir: "m", custom_models_dir: null } });
  if (path === "/api/projects" && method === "POST") return ok(project());
  if (path === "/api/projects") {
    const older = fake.recognition.older && fake.recognition.dismissed < fake.recognition.current;
    const item = { id: "p1", video_path: "C:/invented/talk.mp4", title: "talk", exists: fake.exists, langs: ["zh-TW"], source_lang: "ja", older_recognition: older, duration_s: 60, position_s: 0, opened_at_ms: 0 };
    return ok({ projects: [item], unfinished: [] });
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
  if (path === "/api/projects/p1/rerecognize" && method === "GET") return ok(plan(url.searchParams));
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
const emit = (name: string, data: unknown = {}) => act(async () => stream().emit(name, data));

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("vst.wizard.skipped", "1");
  batch = EMPTY_BATCH;
  sent = [];
  refuse = {};
  unanswered = new Set();
  failOnce = new Map();
  Events.all = [];
  fake = { exists: true, job: null, recognition: { revision: 0, current: 1, older: true, dismissed: 0 }, previous: null, rerun: null, line: "你好。", llm: llm() };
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
      const reply = failed ?? answer(method, at, body);
      return Promise.resolve(new Response(JSON.stringify(reply.body), { status: reply.status }));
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
async function started() {
  await player();
  await asked();
  click("rerun-dialog-confirm");
  await find("rerun-progress");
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
    expect(get("put-back-langs").textContent).toBe(tZhTW("rerun.putBack.langs", { langs: "繁體中文" }));
    click("put-back-dialog-cancel");
    expect(there("put-back-dialog")).toBe(false);
    expect(sent).toEqual([]);
  });

  it("names the backup it saw, then shows what came back", async () => {
    await player();
    click("put-back");
    click("put-back-dialog-confirm");
    await waitFor(() => expect(there("put-back-dialog")).toBe(false));
    expect(sent).toEqual([{ method: "POST", path: "/api/projects/p1/previous/restore", body: { made_at_ms: BACKUP.made_at_ms } }]);
    expect(line()).toContain("舊的字幕");
    await waitFor(() => expect(get("side-status").textContent).toBe(tZhTW("rerun.putBack.done")));
  });

  it("holds the focus while it works, so no shortcut reaches the player behind it", async () => {
    unanswered.add("POST /api/projects/p1/previous/restore");
    await player();
    click("put-back");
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
    click("put-back");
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
