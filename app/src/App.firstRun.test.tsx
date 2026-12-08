// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPTY_BATCH } from "./batch/model";

/** A first run that did not finish: the models arrived, the speech program did not. */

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
vi.mock("./progress/useJob", () => ({ useJob: () => ({ kind: "waiting" }) }));
vi.mock("./batch/notify", () => ({ notifyWindows: () => Promise.resolve() }));
vi.mock("./batch/BatchPanel", () => ({ BatchPanel: () => null }));
vi.mock("./wizard/Wizard", () => ({
  Wizard: ({ onExit }: { onExit: (how: "finished") => void }) => (
    <button type="button" data-testid="wizard" onClick={() => onExit("finished")}>
      finish
    </button>
  ),
}));
import { App } from "./App";

const PROGRAM = "whispercpp-b5454-win-cuda12.4";
let missing: { id: string; type: string; size_bytes: number; local_build: boolean }[] = [];
let jobs: unknown[] = [];
let posts: string[] = [];
let onCpu = false;
/** What the next `/api/setup` answer waits for, and its status. */
let setupAnswers: Promise<number> = Promise.resolve(200);

const job = (state: string) => ({ id: "j1", asset_id: PROGRAM, state, bytes_done: 1, bytes_total: 2, speed_bps: 1, resumed_from: 0, retries: 0, note: null, outcome: null, failure: null });

const reply = (path: string, method: string): unknown => {
  if (method === "POST") posts.push(path);
  if (path === "/api/setup") return { profile: onCpu ? "cpu" : "gpu-24gb", on_cpu: onCpu, missing, download_bytes: missing.reduce((n, m) => n + m.size_bytes, 0) };
  if (path === "/api/registry") return { models: [{ kind: "asr", state: "installed" }, { kind: "llm", state: "installed" }], runtimes: [] };
  if (path === "/api/profile/download") {
    jobs = [job("downloading")];
    return { profile: "gpu-24gb", jobs };
  }
  if (path === "/api/downloads") return jobs;
  if (path === "/api/projects" && method === "POST") return { id: "p1", video_path: "C:/invented/p1.mp4", active_job: null, active_lang: "zh-TW", source_lang: "en", steps: {}, languages: {}, failed_cues: {} };
  if (path === "/api/projects/p1/jobs") return { id: "job1" };
  if (path === "/api/projects") return { projects: [] };
  if (path === "/api/languages") return { default: "zh-TW", languages: [], sources: [] };
  return {};
};

beforeEach(() => {
  localStorage.clear();
  missing = [{ id: PROGRAM, type: "runtime", size_bytes: 684_913_404, local_build: false }];
  jobs = [];
  posts = [];
  onCpu = false;
  setupAnswers = Promise.resolve(200);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url).pathname;
      const status = path === "/api/setup" ? await setupAnswers : 200;
      return new Response(JSON.stringify(reply(path, init?.method ?? "GET")), { status });
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("a first run that stopped before the programs", () => {
  it("opens the setup wizard again", async () => {
    render(<App />);
    expect(await screen.findByTestId("wizard")).toBeTruthy();
    expect(screen.queryByTestId("ready")).toBeNull();
  });

  it("says on the home screen what is missing, and fetches it with one click, for a person who left the wizard", async () => {
    localStorage.setItem("vst.wizard.skipped", "1");
    render(<App />);
    const card = await screen.findByTestId("setup-card");
    expect(card.textContent).toContain(PROGRAM);
    expect(screen.getByTestId("ready").textContent).not.toContain("後端已就緒");

    fireEvent.click(screen.getByTestId("setup-download"));
    await screen.findByTestId(`setup-job-${PROGRAM}`);
    expect(posts).toContain("/api/profile/download");
    expect(screen.queryByTestId("setup-download")).toBeNull();

    missing = [];
    jobs = [job("done")];
    await waitFor(() => expect(screen.queryByTestId("setup-card")).toBeNull(), { timeout: 4000 });
    expect(screen.getByTestId("ready").textContent).toContain("後端已就緒");
  });

  it("offers the download again after it failed, with the reason", async () => {
    localStorage.setItem("vst.wizard.skipped", "1");
    jobs = [{ ...job("failed"), failure: { kind: "io", message: "disk write failed: x" } }];
    render(<App />);
    await screen.findByTestId(`setup-job-${PROGRAM}-error`);
    expect(screen.getByTestId("setup-download")).toBeTruthy();
  });

  it("says the backend is ready and nothing else when nothing is missing", async () => {
    missing = [];
    render(<App />);
    const home = await screen.findByTestId("ready");
    expect(home.textContent).toContain("後端已就緒");
    expect(screen.queryByTestId("setup-card")).toBeNull();
    expect(screen.queryByTestId("wizard")).toBeNull();
  });

  it("shows neither the old card nor ready after the wizard, until the backend has answered again", async () => {
    render(<App />);
    const wizard = await screen.findByTestId("wizard");
    let answer: (status: number) => void = () => undefined;
    setupAnswers = new Promise((resolve) => (answer = resolve));
    missing = [];

    fireEvent.click(wizard);
    const home = await screen.findByTestId("ready");
    expect(screen.queryByTestId("setup-card")).toBeNull();
    expect(home.textContent).not.toContain("後端已就緒");

    answer(200);
    await waitFor(() => expect(screen.getByTestId("ready").textContent).toContain("後端已就緒"));
  });

  it("does not say ready when the backend cannot say what is missing", async () => {
    setupAnswers = Promise.resolve(500);
    render(<App />);
    const home = await screen.findByTestId("ready");
    expect(home.textContent).not.toContain("後端已就緒");
    expect(screen.queryByTestId("setup-card")).toBeNull();
  });
});

describe("a processor that was chosen in the settings", () => {
  it("is said on the progress screen of an import started without going home first", async () => {
    localStorage.setItem("vst.wizard.skipped", "1");
    missing = [];
    render(<App />);
    await screen.findByTestId("ready");
    fireEvent.click(screen.getByTestId("settings-open"));
    onCpu = true;
    fireEvent.change(screen.getByTestId("source-lang"), { target: { value: "en" } });
    fireEvent.change(screen.getByTestId("video-path"), { target: { value: "C:/invented/p1.mp4" } });
    fireEvent.click(screen.getByTestId("import"));
    await screen.findByTestId("importing");
    expect(await screen.findByTestId("importing-cpu")).toBeTruthy();
  });
});

