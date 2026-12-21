// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/I18nProvider";
import { DEFAULTS } from "../settings/settings";
import { Player } from "./Player";

const burns = vi.hoisted(() => [] as { startS: number; endS: number | null }[]);
const burnNow = vi.hoisted(() => ({ state: "running" as "running" | "done" }));

vi.mock("@tauri-apps/api/core", () => ({ convertFileSrc: (p: string) => p, invoke: () => Promise.resolve(null) }));
vi.mock("../api/backend", () => ({ openFolder: () => Promise.resolve(), pickFolder: () => Promise.resolve(null), saveExport: () => Promise.resolve(null) }));
vi.mock("../api/library", async (orig) => ({
  ...(await orig<typeof import("../api/library")>()),
  putPlayback: () => Promise.resolve({ positionS: 0, durationS: 0, offsetMs: 0 }),
  fetchFrameRate: () => Promise.resolve(30),
  fetchMedia: () => Promise.resolve({ frameRate: 25, sizeBytes: 1e8 }),
  fetchThumbnail: () => Promise.resolve(null),
  startBurn: (_b: unknown, _id: string, req: { startS: number; endS: number | null }) => {
    burns.push(req);
    return Promise.resolve({ id: "b1", state: "running", percent: 1, output: "", error: null });
  },
  fetchBurn: () => Promise.resolve({ id: "b1", state: burnNow.state, percent: 100, output: "C:/out/talk.mp4", error: null }),
}));
vi.mock("../summary/useSummary", () => ({ useSummary: () => null }));

const cues = [{ id: 1, startMs: 0, endMs: 4000, src: "Hello there.", lang: "ja", zh: "你好。" }];
const props: ComponentProps<typeof Player> = {
  backend: { port: 1, token: "t" },
  projectId: "p1",
  videoPath: "C:/invented/talk.mp4",
  source: { lang: "ja", keepScript: false },
  settings: DEFAULTS,
  onSettings: () => undefined,
  languages: [{ code: "zh-TW", name: "Traditional Chinese (Taiwan)", nativeName: "繁體中文（台灣）", quality: "stable" }],
  lang: "zh-TW",
  onLang: () => undefined,
  experimental: new Set(),
  addable: [],
  onAddTarget: () => undefined,
  addBlocked: null,
  openTab: "cues",
  onMakeSummary: () => undefined,
  summaryBlocked: null,
  failures: { failed: [], english: [] },
  loaded: { cues, editedIds: [] },
  notice: null,
  playback: { positionS: 60, durationS: 120, offsetMs: 0 },
  hasPrevVideo: false,
  hasNextVideo: false,
  onStep: () => undefined,
  library: <p>library</p>,
  batch: <p>queue</p>,
  batchBadge: null,
  batchRequest: 0,
};

const video = () => screen.getByTestId("video") as HTMLVideoElement;
const click = (id: string) => fireEvent.click(screen.getByTestId(id));

async function playerAt(seconds: number, over: Partial<ComponentProps<typeof Player>> = {}) {
  render(
    <I18nProvider initial="zh-TW">
      <Player {...props} playback={{ positionS: 0, durationS: 120, offsetMs: 0 }} {...over} />
    </I18nProvider>,
  );
  Object.defineProperty(video(), "duration", { configurable: true, value: 120 });
  video().currentTime = seconds;
  fireEvent(video(), new Event("durationchange"));
  await act(() => Promise.resolve());
}

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  Object.defineProperty(HTMLElement.prototype, "clientWidth", { configurable: true, get: () => 1000 });
  HTMLVideoElement.prototype.requestVideoFrameCallback = () => 1;
  HTMLVideoElement.prototype.cancelVideoFrameCallback = () => undefined;
  HTMLVideoElement.prototype.pause = () => undefined;
  HTMLVideoElement.prototype.play = () => Promise.resolve();
  HTMLCanvasElement.prototype.getContext = () => null;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  burns.length = 0;
  burnNow.state = "running";
});

describe("the range picker opened from the player", () => {
  it("does not carry the player's resume message into the picker", async () => {
    await playerAt(60, { playback: { positionS: 60, durationS: 120, offsetMs: 0 } });
    fireEvent(video(), new Event("loadedmetadata"));
    await screen.findByTestId("toast");
    click("export-menu");
    click("export-burn-range");
    await screen.findByTestId("range-burn");
    expect(screen.queryByTestId("toast")).toBeNull();
  });

  it("keeps the toast of a finished burn, with its open-folder button, when the picker opens", async () => {
    await playerAt(10);
    burnNow.state = "done";
    click("export-menu");
    click("export-burn-clip");
    expect((await screen.findByTestId("toast-text")).textContent).toContain("C:/out/talk.mp4");
    click("export-menu");
    click("export-burn-range");
    await screen.findByTestId("range-burn");
    expect(screen.getByTestId("toast-action")).toBeTruthy();
  });

  it("gives the focus back to the export button when it closes, by Escape or by its close button", async () => {
    await playerAt(10);
    for (const how of ["escape", "close"] as const) {
      click("export-menu");
      click("export-burn-range");
      const dialog = await screen.findByTestId("range-burn");
      if (how === "escape") fireEvent.keyDown(dialog, { key: "Escape" });
      else click("rb-close");
      expect(screen.queryByTestId("range-burn")).toBeNull();
      expect(document.activeElement).toBe(screen.getByTestId("export-menu"));
    }
  });
});

describe("the 30 s clip", () => {
  it("makes the last 30 s when less than a second of the video is left", async () => {
    await playerAt(119.6);
    click("export-menu");
    click("export-burn-clip");
    await act(() => Promise.resolve());
    expect(burns).toEqual([expect.objectContaining({ startS: 90, endS: 120 })]);
  });

  it("makes 30 s from the position when there is room", async () => {
    await playerAt(10);
    click("export-menu");
    click("export-burn-clip");
    await act(() => Promise.resolve());
    expect(burns).toEqual([expect.objectContaining({ startS: 10, endS: 40 })]);
  });
});
