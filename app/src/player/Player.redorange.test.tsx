// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/I18nProvider";
import { DEFAULTS } from "../settings/settings";
import { Player } from "./Player";

vi.mock("@tauri-apps/api/core", () => ({ convertFileSrc: (p: string) => p, invoke: () => Promise.resolve(null) }));
vi.mock("../api/backend", () => ({ openFolder: () => Promise.resolve(), pickFolder: () => Promise.resolve(null), saveExport: () => Promise.resolve(null) }));
vi.mock("../api/library", async (orig) => ({
  ...(await orig<typeof import("../api/library")>()),
  putPlayback: () => Promise.resolve({ positionS: 0, durationS: 0, offsetMs: 0 }),
  fetchMedia: () => Promise.resolve({ frameRate: 25, sizeBytes: 1e8 }),
  fetchThumbnail: () => Promise.resolve(null),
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
  playback: { positionS: 0, durationS: 120, offsetMs: 0 },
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
const redo = (over: Partial<NonNullable<ComponentProps<typeof Player>["redoRange"]>> = {}) => ({ blocked: null, onChanged: () => undefined, ...over });

function player(over: Partial<ComponentProps<typeof Player>> = {}) {
  return (
    <I18nProvider initial="en">
      <Player {...props} {...over} />
    </I18nProvider>
  );
}

async function playerAt(seconds: number, over: Partial<ComponentProps<typeof Player>> = {}) {
  const view = render(player(over));
  Object.defineProperty(video(), "duration", { configurable: true, value: 120 });
  video().currentTime = seconds;
  fireEvent(video(), new Event("durationchange"));
  await act(() => Promise.resolve());
  return view;
}

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("fetch", () => Promise.resolve(new Response("null", { status: 404 })));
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
});

describe("recognizing a part again, from the player", () => {
  it("opens from the row of the stretch without subtitles on exactly that stretch, and gives the focus back to the row on Escape", async () => {
    await playerAt(30, { redoRange: redo() });
    const row = screen.getByTestId("cue-hole");
    expect(row.textContent).toContain("No subtitles from 0:04 to 2:00, 1 min 56 s");
    const open = screen.getByTestId("cue-hole-redo");
    open.focus();
    fireEvent.click(open);
    const dialog = await screen.findByTestId("redo-range");
    expect([(screen.getByTestId("rr-in") as HTMLInputElement).value, (screen.getByTestId("rr-out") as HTMLInputElement).value]).toEqual(["0:04.000", "2:00.000"]);
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.queryByTestId("redo-range")).toBeNull();
    expect(document.activeElement).toBe(open);
  });

  it("opens from the button under the list on 30 s from where the player is, away from any hole, and gives the focus back to it", async () => {
    await playerAt(1, { redoRange: redo() });
    const open = screen.getByTestId("redo-range-open");
    expect(open.textContent).toBe("Subtitles missing or wrong? Recognize a part again");
    open.focus();
    fireEvent.click(open);
    const dialog = await screen.findByTestId("redo-range");
    expect([(screen.getByTestId("rr-in") as HTMLInputElement).value, (screen.getByTestId("rr-out") as HTMLInputElement).value]).toEqual(["0:01.000", "0:31.000"]);
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(document.activeElement).toBe(open);
  });

  it("is no longer in the export menu", async () => {
    await playerAt(10, { redoRange: redo() });
    click("export-menu");
    expect(screen.getByTestId("export-burn-range")).toBeTruthy();
    expect(screen.queryByTestId("export-redo-range")).toBeNull();
  });

  it("is not offered while something holds the video, such as a rerun of the whole of it", async () => {
    const why = "This video is being recognized again";
    await playerAt(10, { redoRange: redo({ blocked: why }) });
    for (const id of ["cue-hole-redo", "redo-range-open"]) {
      const button = screen.getByTestId(id) as HTMLButtonElement;
      expect([button.disabled, button.title]).toEqual([true, why]);
    }
  });

  it("shows no way in on a player that cannot do it", async () => {
    await playerAt(10);
    expect(screen.queryByTestId("cue-hole")).toBeNull();
    expect(screen.queryByTestId("redo-range-open")).toBeNull();
  });
});
