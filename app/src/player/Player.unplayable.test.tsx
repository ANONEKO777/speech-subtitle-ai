// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/I18nProvider";
import { DEFAULTS } from "../settings/settings";
import { Player } from "./Player";

let pictureRate: number | null = null;
let savedLengths: number[] = [];

vi.mock("@tauri-apps/api/core", () => ({ convertFileSrc: (p: string) => p, invoke: () => Promise.resolve(null) }));
vi.mock("../api/backend", () => ({ openFolder: () => Promise.resolve(), pickFolder: () => Promise.resolve(null), saveExport: () => Promise.resolve(null) }));
vi.mock("../api/library", async (orig) => ({
  ...(await orig<typeof import("../api/library")>()),
  putPlayback: (_backend: unknown, _id: string, change: { durationS?: number }) => {
    if (change.durationS !== undefined) savedLengths.push(change.durationS);
    return Promise.resolve({ positionS: 0, durationS: 0, offsetMs: 0 });
  },
  fetchFrameRate: () => Promise.resolve(pictureRate),
  fetchThumbnail: () => Promise.resolve(null),
}));
vi.mock("../summary/useSummary", () => ({ useSummary: () => null }));

const props: Omit<ComponentProps<typeof Player>, "projectId" | "videoPath"> = {
  backend: { port: 1, token: "t" },
  source: { lang: "en", keepScript: false },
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
  loaded: { cues: [{ id: 1, startMs: 0, endMs: 4000, src: "Hello there.", lang: "en", zh: "你好。" }], editedIds: [] },
  notice: null,
  playback: { positionS: 0, durationS: 120, offsetMs: 0 },
  hasPrevVideo: false,
  hasNextVideo: false,
  onStep: () => undefined,
  library: <p>library</p>,
  batch: <p>queue</p>,
  batchBadge: null,
  batchRequest: 0,
};

const playing = (projectId: string, videoPath: string, more: Partial<ComponentProps<typeof Player>> = {}) => (
  <I18nProvider initial="en">
    <Player {...props} {...more} projectId={projectId} videoPath={videoPath} />
  </I18nProvider>
);
const cannotPlay = () => fireEvent.error(screen.getByTestId("video"));

beforeEach(() => {
  savedLengths = [];
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("fetch", () => Promise.resolve(new Response("null", { status: 404 })));
  HTMLVideoElement.prototype.requestVideoFrameCallback = () => 1;
  HTMLVideoElement.prototype.cancelVideoFrameCallback = () => undefined;
  HTMLVideoElement.prototype.pause = () => undefined;
  HTMLCanvasElement.prototype.getContext = () => null;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("the notice that a file cannot be played", () => {
  it("goes when another video is opened, and comes back only for a file that fails", async () => {
    const view = render(playing("p1", "C:/invented/old.wmv"));
    await act(() => Promise.resolve());
    cannotPlay();
    expect(screen.getByTestId("unplayable").textContent).toContain("This WMV file cannot be played");

    view.rerender(playing("p2", "C:/invented/talk.mp4"));
    expect(screen.queryByTestId("unplayable")).toBeNull();

    view.rerender(playing("p1", "C:/invented/old.wmv"));
    expect(screen.queryByTestId("unplayable")).toBeNull();
    cannotPlay();
    expect(screen.getByTestId("unplayable").textContent).toContain("This WMV file cannot be played");
  });

  it("comes with no offer to recognize a part that the file does not have, and its guessed length is not saved", async () => {
    const redoRange = { blocked: null, onChanged: () => undefined };
    const loads = (seconds: number, width = 0) => {
      const video = screen.getByTestId("video");
      Object.defineProperty(video, "duration", { configurable: true, value: seconds });
      Object.defineProperty(video, "videoWidth", { configurable: true, value: width });
      fireEvent.loadedMetadata(video);
    };
    const view = render(playing("p1", "C:/invented/broadcast.ts", { redoRange }));
    await act(() => Promise.resolve());
    loads(292);
    expect(screen.getByTestId("cue-hole").textContent).toContain("No subtitles from 0:04 to 4:52");
    cannotPlay();
    expect(screen.queryByTestId("cue-hole")).toBeNull();

    view.rerender(playing("p2", "C:/invented/talk.mp4", { redoRange }));
    expect(savedLengths).toEqual([]);
    loads(60, 640);
    expect(screen.getByTestId("cue-hole").textContent).toContain("No subtitles from 0:04 to 1:00");
    cannotPlay();
    expect(screen.getByTestId("unplayable")).toBeTruthy();
    expect(screen.getByTestId("cue-hole").textContent).toContain("No subtitles from 0:04 to 1:00");
    view.unmount();
    expect(savedLengths).toEqual([60]);
  });

  it("is shown when only the sound of a video plays, and not for a file that has no picture", async () => {
    const loads = async () => {
      fireEvent.loadedData(screen.getByTestId("video"));
      await act(() => Promise.resolve());
    };
    pictureRate = 25;
    const view = render(playing("p1", "C:/invented/theora.ogv"));
    await loads();
    expect(screen.getByTestId("unplayable").textContent).toContain("This OGV file cannot be played");

    pictureRate = null;
    view.rerender(playing("p2", "C:/invented/talk.flac"));
    await loads();
    expect(screen.queryByTestId("unplayable")).toBeNull();
  });
});
