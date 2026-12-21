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
const redo = (over: Partial<NonNullable<ComponentProps<typeof Player>["redoRange"]>> = {}) => ({ blocked: null, request: 0, onChanged: () => undefined, ...over });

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
  it("opens from the export menu next to burning a part, on the hole the player was in, and closes on Escape", async () => {
    await playerAt(30, { redoRange: redo() });
    click("export-menu");
    expect(screen.getByTestId("export-redo-range").textContent).toBe("Recognize a part again");
    click("export-redo-range");
    const dialog = await screen.findByTestId("redo-range");
    expect([(screen.getByTestId("rr-in") as HTMLInputElement).value, (screen.getByTestId("rr-out") as HTMLInputElement).value]).toEqual(["0:04.000", "2:00.000"]);
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.queryByTestId("redo-range")).toBeNull();
    expect(document.activeElement).toBe(screen.getByTestId("export-menu"));
  });

  it("opens each time the count from outside goes up, as the button beside the rerun does", async () => {
    const { rerender } = await playerAt(10, { redoRange: redo() });
    expect(screen.queryByTestId("redo-range")).toBeNull();
    rerender(player({ redoRange: redo({ request: 1 }) }));
    expect(await screen.findByTestId("redo-range")).toBeTruthy();
  });

  it("is not offered while something holds the video, such as a rerun of the whole of it", async () => {
    await playerAt(10, { redoRange: redo({ blocked: "This video is being recognized again" }) });
    click("export-menu");
    expect((screen.getByTestId("export-redo-range") as HTMLButtonElement).disabled).toBe(true);
  });

  it("is not in the menu of a player that cannot do it", async () => {
    await playerAt(10);
    click("export-menu");
    expect(screen.queryByTestId("export-redo-range")).toBeNull();
  });
});
