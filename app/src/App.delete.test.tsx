// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPTY_BATCH } from "./batch/model";
import { tZhTW } from "./i18n";
import { QUEUE_KEY } from "./player/queue";

/** Deleting a video from the library, through the whole window: what the person sees and what is sent. */

const backend = { port: 1, token: "t" };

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
vi.mock("./batch/useBatch", () => ({ useBatch: () => EMPTY_BATCH }));
vi.mock("./batch/notify", () => ({ notifyWindows: () => Promise.resolve() }));
vi.mock("./manage/api", async (orig) => ({ ...(await orig<typeof import("./manage/api")>()), fetchSetup: () => Promise.resolve({ profile: "gpu-24gb", missing: [], downloadBytes: 0 }) }));
import { App } from "./App";

const target = (code: string, name: string) => ({ code, name, native_name: name, experimental: false });
const languages = {
  default: "zh-TW",
  languages: [{ code: "zh-TW", name: "Traditional Chinese", native_name: "繁體中文", quality: "stable" }],
  sources: [{ code: "ja", available: true, targets: [target("zh-TW", "Traditional Chinese")] }],
};

const FACTS = {
  video_path: "C:/invented/talk.mp4",
  video_exists: true,
  readable: true,
  subtitle_langs: ["zh-TW"],
  transcript: true,
  edited_lines: 3,
  unreadable_edits: false,
  summary_langs: ["zh-TW"],
  unfinished_langs: [] as string[],
  set_aside: 0,
  backup: { made_at_ms: 1_800_000_000_000, langs: ["zh-TW"], edited_lines: 0, unreadable_edits: false },
  pending_rerun: false,
  batch_rows: 0,
  kept: [] as string[],
  linked_to: null as string | null,
  token: "one",
};

let facts: typeof FACTS;
let present: string[];
let unreadable: boolean;
/** The requests that change something, and what was on screen when each was sent. */
let sent: { method: string; url: string; player: boolean }[];
let refuse: Record<string, { status: number; body: unknown }>;
let unfinished: unknown;

const refusal = (code: string, message: string) => ({ status: 409, body: { detail: message, notices: [{ code, params: {}, message }] } });

const item = (id: string, title: string) => ({ id, video_path: `C:/invented/${title}.mp4`, title, exists: true, langs: ["zh-TW"], source_lang: "ja", older_recognition: false, duration_s: 60, position_s: 0, opened_at_ms: id === "p1" ? 5 : 0, rerun_job: null });

function answer(method: string, url: URL): { status: number; body: unknown } {
  const path = url.pathname;
  const refused = refuse[`${method} ${path}`];
  if (refused) return refused;
  const ok = (value: unknown) => ({ status: 200, body: value });
  if (path === "/api/languages") return ok(languages);
  if (path === "/api/problems") return ok({ problems: [] });
  if (path === "/api/settings") return ok({ ui_language: "zh-TW", llm: { source: "builtin" }, cloud_consent_text: "", problem: null, storage: { user_data: "u", models_dir: "m", custom_models_dir: null } });
  const project = { id: "p1", video_path: "C:/invented/talk.mp4", active_job: null, active_lang: "zh-TW", source_lang: "ja", steps: { translate: { status: "done" } }, languages: { "zh-TW": { translate: { status: "done" } } }, failed_cues: {}, recognition: null, previous: null, rerun: null };
  if (path === "/api/projects" && method === "POST") return ok(project);
  if (path === "/api/projects")
    return ok({
      projects: present.map((id) => item(id, id === "p1" ? "talk" : "other")),
      unfinished: [],
      ...(unreadable ? { unreadable: [{ id: "u1", video_path: null, title: "broken" }] } : {}),
    });
  if (path.endsWith("/deletion")) return ok(facts);
  if (method === "DELETE") {
    const id = path.split("/").at(-1)!;
    present = present.filter((p) => p !== id);
    if (id === "u1") unreadable = false;
    return ok({ unfinished });
  }
  if (path === "/api/projects/p1") return ok(project);
  if (path === "/api/projects/p1/subtitles") return ok({ cues: [{ id: 1, start_ms: 0, end_ms: 1000, src: "こんにちは。", lang: "ja", zh: "你好。" }] });
  if (path === "/api/projects/p1/edits") return ok({ ids: [] });
  if (path === "/api/projects/p1/summary") return { status: 409, body: { detail: "none" } };
  if (path === "/api/projects/p1/playback") return ok({ position_s: 0, duration_s: 60, offset_ms: 0 });
  return ok({});
}

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("vst.wizard.skipped", "1");
  facts = { ...FACTS };
  present = ["p1", "p2"];
  unreadable = false;
  sent = [];
  refuse = {};
  unfinished = null;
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
      const at = new URL(url);
      if (method === "DELETE") sent.push({ method, url: at.pathname + at.search, player: screen.queryByTestId("video") !== null });
      const reply = answer(method, at);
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

const press = (testid: string) => act(async () => void fireEvent.click(screen.getByTestId(testid)));
const confirmButton = () => screen.getByTestId<HTMLButtonElement>("delete-dialog-confirm");

async function askAbout(testid: string) {
  render(<App />);
  await screen.findByTestId(testid);
  await press(testid);
  await waitFor(() => expect(confirmButton().disabled).toBe(false));
}

describe("deleting a video from the library", () => {
  it("says what is lost and that the video stays, and sends nothing until confirmed", async () => {
    await askAbout("lib-delete-p1");

    const lost = within(screen.getByTestId("delete-lost")).getAllByRole("listitem").map((li) => li.textContent);
    expect(lost).toEqual([
      tZhTW("libraryDelete.lost.subtitles", { langs: "繁體中文" }),
      tZhTW("libraryDelete.lost.transcript"),
      "你手動修改過的 3 句字幕",
      tZhTW("libraryDelete.lost.summary", { langs: "繁體中文" }),
      expect.stringContaining("保留的備份（最後變更於 "),
      tZhTW("libraryDelete.lost.playback"),
    ]);
    expect(screen.getByTestId("delete-video").textContent).toBe(tZhTW("libraryDelete.videoStays", { path: "C:/invented/talk.mp4" }));
    expect(document.activeElement).toBe(screen.getByTestId("delete-dialog-cancel"));

    await press("delete-dialog-cancel");

    expect(screen.queryByTestId("delete-dialog")).toBeNull();
    expect(sent).toEqual([]);
    expect(screen.getByTestId("lib-p1")).toBeTruthy();
  });

  it("names the subtitles and hand edits that only the backup has, and what else goes", async () => {
    facts = {
      ...FACTS,
      edited_lines: 0,
      unfinished_langs: ["ko"],
      set_aside: 2,
      backup: { made_at_ms: 1_800_000_000_000, langs: ["zh-TW", "ja"], edited_lines: 5, unreadable_edits: true },
    };
    await askAbout("lib-delete-p1");

    const lost = screen.getByTestId("delete-lost").textContent;
    expect(lost).toContain(tZhTW("libraryDelete.lost.backupOnly", { langs: "日本語" }));
    expect(lost).toContain("備份裡你手動修改過的 5 句字幕");
    expect(lost).toContain(tZhTW("libraryDelete.lost.backupEditsUnreadable"));
    expect(lost).toContain(tZhTW("libraryDelete.lost.unfinished", { langs: "한국어" }));
    expect(lost).toContain("本軟體另外移開保存的 2 個損壞檔案");
  });

  it("lists nothing as deleted that stays where a linked folder leads", async () => {
    facts = { ...FACTS, subtitle_langs: [], transcript: false, edited_lines: 0, summary_langs: [], backup: null as never, linked_to: "D:/moved" };
    await askAbout("lib-delete-p1");

    expect(screen.queryByTestId("delete-lost")).toBeNull();
    expect(screen.queryByText(tZhTW("libraryDelete.lostHeading"))).toBeNull();
    expect(screen.getByTestId("delete-linked").textContent).toBe(tZhTW("libraryDelete.linked", { path: "D:/moved" }));
  });

  it.each(["lib-delete-p1", "recent-delete-p1"])("deletes from either list (%s) and takes the video out of the play queue", async (from) => {
    localStorage.setItem(QUEUE_KEY, JSON.stringify({ ids: ["p1", "p2"], current: null }));
    await askAbout(from);

    await press("delete-dialog-confirm");

    await waitFor(() => expect(screen.queryByTestId("lib-p1")).toBeNull());
    expect(sent).toEqual([{ method: "DELETE", url: "/api/projects/p1?seen=one", player: false }]);
    expect(screen.queryByTestId("delete-dialog")).toBeNull();
    expect(JSON.parse(localStorage.getItem(QUEUE_KEY)!).ids).toEqual(["p2"]);
    expect(screen.getByText(tZhTW("libraryDelete.done", { video: "talk" }))).toBeTruthy();
  });

  it("asks again when what the video holds changed while the question was open", async () => {
    await askAbout("lib-delete-p1");
    facts = { ...FACTS, edited_lines: 4, token: "two" };

    await press("delete-dialog-confirm");

    expect(sent).toEqual([]);
    expect(screen.getByTestId("delete-changed")).toBeTruthy();
    expect(screen.getByTestId("delete-lost").textContent).toContain("你手動修改過的 4 句字幕");
    await press("delete-dialog-confirm");
    expect(sent).toEqual([]);

    await act(() => new Promise<void>((resolve) => setTimeout(resolve, 700)));
    await press("delete-dialog-confirm");

    expect(sent.map((s) => s.url)).toEqual(["/api/projects/p1?seen=two"]);
  });

  it("says why a video that is in use cannot be deleted, and offers no way on", async () => {
    refuse["GET /api/projects/p1/deletion"] = refusal("delete.inBatch", "The batch is processing this video.");
    render(<App />);
    await screen.findByTestId("lib-delete-p1");

    await press("lib-delete-p1");

    expect((await screen.findByTestId("delete-refusal")).textContent).toBe(tZhTW("notice.delete.inBatch"));
    expect(confirmButton().disabled).toBe(true);
    expect(sent).toEqual([]);
  });

  it("deletes nothing when something started using the video after the question", async () => {
    await askAbout("lib-delete-p1");
    refuse["GET /api/projects/p1/deletion"] = refusal("delete.jobActive", "A job is running.");

    await press("delete-dialog-confirm");

    expect(sent).toEqual([]);
    expect(screen.getByTestId("delete-refusal").textContent).toBe(tZhTW("notice.delete.jobActive"));
    expect(screen.getByTestId("lib-p1")).toBeTruthy();
  });

  it("leaves the player before the open video is deleted", async () => {
    render(<App />);
    await screen.findByTestId("lib-play-p1");
    await press("lib-play-p1");
    await screen.findByTestId("video");
    await press("tab-library");
    await press("lib-delete-p1");
    await waitFor(() => expect(confirmButton().disabled).toBe(false));

    await press("delete-dialog-confirm");

    expect(sent).toEqual([{ method: "DELETE", url: "/api/projects/p1?seen=one", player: false }]);
    expect(screen.queryByTestId("video")).toBeNull();
    await waitFor(() => expect(screen.queryByTestId("lib-p1")).toBeNull());
  });

  it("stays in the player when another video is deleted from beside it", async () => {
    render(<App />);
    await screen.findByTestId("lib-play-p1");
    await press("lib-play-p1");
    await screen.findByTestId("video");
    await press("tab-library");
    facts = { ...FACTS, video_path: "C:/invented/other.mp4" };
    await press("lib-delete-p2");
    await waitFor(() => expect(confirmButton().disabled).toBe(false));

    await press("delete-dialog-confirm");

    expect(sent).toEqual([{ method: "DELETE", url: "/api/projects/p2?seen=one", player: true }]);
    expect(screen.getByTestId("video")).toBeTruthy();
  });

  it("lists a video whose record cannot be read, and deletes it", async () => {
    present = [];
    unreadable = true;
    facts = { ...FACTS, readable: false, video_path: null as unknown as string, video_exists: false };
    await askAbout("unreadable-delete-u1");

    expect(screen.getByTestId("delete-unreadable")).toBeTruthy();
    expect(screen.getByTestId("delete-video").textContent).toBe(tZhTW("libraryDelete.videoUnknown"));

    await press("delete-dialog-confirm");

    await waitFor(() => expect(screen.queryByTestId("unreadable-u1")).toBeNull());
    expect(sent.map((s) => s.url)).toEqual(["/api/projects/u1?seen=one"]);
  });

  it("names what stays, and says when the video file is already gone", async () => {
    facts = { ...FACTS, video_exists: false, kept: ["C:/invented/data/talk.srt"], linked_to: "E:/elsewhere" };
    await askAbout("lib-delete-p1");

    expect(screen.getByTestId("delete-video").textContent).toBe(tZhTW("libraryDelete.videoMissing", { path: "C:/invented/talk.mp4" }));
    expect(screen.getByTestId("delete-kept").textContent).toContain("C:/invented/data/talk.srt");
    expect(screen.getByTestId("delete-linked").textContent).toContain("E:/elsewhere");
  });

  it("says when some data could not be removed yet", async () => {
    const message = "The video is no longer in the library.";
    unfinished = { error: message, error_notices: [{ code: "delete.unfinished", params: { folder: "C:/invented/data", error: "held" }, message }] };
    await askAbout("lib-delete-p1");

    await press("delete-dialog-confirm");

    await waitFor(() => expect(screen.queryByTestId("lib-p1")).toBeNull());
    expect(screen.getByText(tZhTW("notice.delete.unfinished", { folder: "C:/invented/data", error: "held" }))).toBeTruthy();
  });
});
