// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPTY_BATCH } from "./batch/model";
import { tZhTW } from "./i18n";
import type { JobView } from "./progress/job";

const backend = { port: 1, token: "t" };
let refusal: unknown = null;
let jobRefusal: unknown = null;
let jobView: JobView = { kind: "waiting" };

vi.mock("@tauri-apps/api/core", () => ({ convertFileSrc: (p: string) => p, invoke: () => Promise.resolve(null) }));
vi.mock("./api/backend", () => ({
  watchBackend: (onStatus: (s: unknown) => void) => {
    onStatus({ kind: "ready", backend });
    return Promise.resolve(() => undefined);
  },
  allowVideo: () => (refusal === null ? Promise.resolve() : Promise.reject(refusal)),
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
vi.mock("./progress/useJob", () => ({ useJob: () => jobView }));
import { App } from "./App";

const languages = {
  default: "zh-TW",
  languages: [{ code: "zh-TW", name: "Traditional Chinese", native_name: "繁體中文（台灣）", quality: "stable" }],
  sources: [{ code: "en", available: true, targets: [{ code: "zh-TW", name: "Traditional Chinese", native_name: "繁體中文（台灣）", experimental: false }] }],
};
const project = { id: "p1", video_path: "C:/invented/p1.mp4", active_job: null, active_lang: "zh-TW", source_lang: "en", steps: {}, languages: {}, failed_cues: {} };
const unfinished = [{ id: "p2", video_path: "C:/invented/p2.mp4", title: "p2", exists: true, source_lang: "en", target_lang: "zh-TW", step: "asr" }];

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("vst.wizard.skipped", "1");
  refusal = null;
  jobRefusal = null;
  jobView = { kind: "waiting" };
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
      const json = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status }));
      if (/\/jobs$/.test(path) && init?.method === "POST") return jobRefusal === null ? json({ id: "j1" }) : json(jobRefusal, 400);
      if (path.startsWith("/api/languages")) return json(languages);
      if (path === "/api/projects" && init?.method === "POST") return json(project);
      if (path === "/api/projects") return json({ projects: [], unfinished });
      if (path === "/api/problems") return json({ problems: [] });
      return json({});
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function importPath(path: string) {
  render(<App />);
  await screen.findByTestId("unfinished-resume-p2");
  fireEvent.change(screen.getByTestId("source-lang"), { target: { value: "en" } });
  fireEvent.change(screen.getByTestId("video-path"), { target: { value: path } });
  fireEvent.click(screen.getByTestId("import"));
  return screen.findByTestId("error");
}
const refused = (code: string, params: Record<string, string>, message: string) => ({ message, notices: [{ code, params, message }] });
const said = () => screen.getByTestId("error-message").textContent ?? "";

describe("an import that is refused", () => {
  it("leaves the home screen and its lists in place, under a message that can be closed back to the path box", async () => {
    refusal = refused("shell.file.notMedia", { path: "C:/invented/readme.txt" }, "C:/invented/readme.txt is not a video or audio file");

    await importPath("C:/invented/readme.txt");

    expect(screen.getByTestId("ready")).toBeTruthy();
    expect(screen.getByTestId("unfinished-resume-p2")).toBeTruthy();
    expect(screen.getByTestId("batch-panel")).toBeTruthy();
    fireEvent.click(screen.getByTestId("error-close"));
    await waitFor(() => expect(screen.queryByTestId("error")).toBeNull());
    expect(screen.getByTestId("ready")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByTestId("video-path"));
  });

  it("says a missing file in plain words and keeps the system's text under the details", async () => {
    const path = "D:/nowhere/talk.mp4";
    const error = "The system cannot find the path specified. (os error 3)";
    refusal = refused("shell.file.unreadable", { path, error }, `cannot read ${path}: ${error}`);

    await importPath(path);

    expect(said()).toBe(tZhTW("errors.fileUnopenable", { file: path }));
    expect(screen.getByTestId("error-detail").textContent).toContain("(os error 3)");
  });

  it("says that components are missing, not which program path, and leads to the settings", async () => {
    const path = "C:/ud/runtimes/whisper-cli.exe";
    const message = `whispercpp program not found: ${path}`;
    jobRefusal = { detail: message, notices: [{ code: "resolve.programMissing", params: { engine: "whispercpp", path }, message }] };

    await importPath("C:/invented/p1.mp4");

    expect(said()).toBe(tZhTW("errors.componentsMissing"));
    expect(screen.getByTestId("error-detail").textContent).toContain(path);
    fireEvent.click(screen.getByTestId("error-settings"));
    await waitFor(() => expect(screen.queryByTestId("error")).toBeNull());
    expect(screen.getByTestId("settings-open").getAttribute("aria-pressed")).toBe("true");
  });

  it("says a run on a broken video in plain words, without the tool's output in the message", async () => {
    const detail = "[mov,mp4,m4a] moov atom not found";
    const message = `ffprobe could not read fake.mp4: ${detail}`;
    jobView = { kind: "failed", error: { text: message, notices: [{ code: "audio.probeFailed", params: { video: "fake.mp4", detail }, message }] } };

    await importPath("C:/invented/p1.mp4");

    expect(said()).toBe(tZhTW("app.processingFailed", { reason: tZhTW("errors.mediaUnreadable", { file: "fake.mp4" }) }));
    expect(screen.getByTestId("error-detail").textContent).toContain(detail);
    expect(screen.getByTestId("ready")).toBeTruthy();
  });
});
