// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPTY_BATCH } from "./batch/model";

const backend = { port: 1, token: "t" };
/** The language of the last job of the video. */
let activeLang = "zh-TW";
let translated = ["zh-TW", "en"];
const asked: string[] = [];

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
vi.mock("./summary/useSummary", () => ({ useSummary: () => null }));
import { App } from "./App";

const language = (code: string) => ({ code, name: code, native_name: code, quality: "stable" });
const known = {
  default: "zh-TW",
  languages: [language("zh-TW"), language("en")],
  sources: [{ code: "ja", available: true, targets: [language("zh-TW"), language("en")] }],
};
const project = () => ({
  id: "p1",
  video_path: "C:/invented/p1.mp4",
  active_job: null,
  active_lang: activeLang,
  source_lang: "ja",
  keep_script: false,
  steps: { translate: { status: "done" } },
  languages: Object.fromEntries(translated.map((code) => [code, { translate: { status: "done" } }])),
  failed_cues: {},
});
const listed = { id: "p1", video_path: "C:/invented/p1.mp4", title: "p1", exists: true, langs: ["zh-TW", "en"], source_lang: "ja" };

const reply = (path: string): unknown => {
  if (path === "/api/problems") return { problems: [] };
  if (path.startsWith("/api/languages")) return known;
  if (path === "/api/projects") return { ...project(), projects: [listed], unfinished: [] };
  if (/\/subtitles/.test(path)) return { cues: [{ id: 1, start_ms: 0, end_ms: 1000, src: "こんにちは。", lang: "ja", zh: "你好。" }] };
  if (/\/edits/.test(path)) return { ids: [] };
  if (/\/playback/.test(path)) return { position_s: 0, duration_s: 10, offset_ms: 0 };
  if (/^\/api\/projects\/[^/]+$/.test(path)) return project();
  return {};
};

beforeEach(() => {
  activeLang = "zh-TW";
  translated = ["zh-TW", "en"];
  asked.length = 0;
  localStorage.clear();
  localStorage.setItem("vst.wizard.skipped", "1");
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe = () => undefined;
      disconnect = () => undefined;
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      const { pathname, search } = new URL(url);
      if (/\/subtitles/.test(pathname)) asked.push(search);
      return Promise.resolve(new Response(JSON.stringify(reply(pathname))));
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

const shown = async () => ((await screen.findByTestId("lang-select")) as HTMLSelectElement).value;

async function openFromLibrary() {
  fireEvent.click(await screen.findByTestId("lib-play-p1"));
  return shown();
}

async function leave() {
  fireEvent.click(screen.getByTestId("home"));
  await screen.findByTestId("lib-play-p1");
}

describe("opening a video from the library", () => {
  it("shows the subtitle language last shown, not that of the last job", async () => {
    render(<App />);
    expect(await openFromLibrary()).toBe("zh-TW");
    fireEvent.change(screen.getByTestId("lang-select"), { target: { value: "en" } });
    await waitFor(async () => expect(await shown()).toBe("en"));
    await leave();
    expect(await openFromLibrary()).toBe("en");
  });

  it("remembers it after the window is opened again", async () => {
    const first = render(<App />);
    await openFromLibrary();
    fireEvent.change(screen.getByTestId("lang-select"), { target: { value: "en" } });
    await waitFor(async () => expect(await shown()).toBe("en"));
    first.unmount();
    render(<App />);
    expect(await openFromLibrary()).toBe("en");
  });

  it("falls back to the last job's language once the video no longer has the one shown", async () => {
    render(<App />);
    await openFromLibrary();
    fireEvent.change(screen.getByTestId("lang-select"), { target: { value: "en" } });
    await waitFor(async () => expect(await shown()).toBe("en"));
    await leave();
    translated = ["zh-TW"];
    asked.length = 0;
    fireEvent.click(screen.getByTestId("lib-play-p1"));
    await waitFor(() => expect(asked).toEqual([expect.stringContaining("target_lang=zh-TW")]));
  });
});
