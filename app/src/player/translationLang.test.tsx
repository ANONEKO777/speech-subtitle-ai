// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import type { CueEditing } from "../editor/useCueEditing";
import { fresh } from "../editor/state";
import { DEFAULTS } from "../settings/settings";
import type { Cue } from "./cues";
import type { FailedKind } from "./failures";
import { Player } from "./Player";
import { SidePanel, type Tab } from "./SidePanel";

vi.mock("@tauri-apps/api/core", () => ({ convertFileSrc: (p: string) => p, invoke: () => Promise.resolve(null) }));
vi.mock("../api/library", async (orig) => ({
  ...(await orig<typeof import("../api/library")>()),
  putPlayback: () => Promise.resolve({ positionS: 0, durationS: 0, offsetMs: 0 }),
  fetchFrameRate: () => Promise.resolve(30),
}));
vi.mock("../summary/useSummary", () => ({ useSummary: () => null }));

/** Translated text names its own language, so its characters take that language's glyphs whatever the window speaks. */
const cues: readonly Cue[] = [
  { id: 1, startMs: 0, endMs: 1000, src: "こんにちは。", lang: "ja", zh: "你好。" },
  { id: 2, startMs: 1000, endMs: 2000, src: "ありがとう。", lang: "ja", zh: "Thank you." },
  { id: 3, startMs: 2000, endMs: 3000, src: "さようなら。", lang: "ja", zh: "さようなら。" },
];

const editing = (editingId: number | null) =>
  ({
    state: fresh(cues, []),
    editingId,
    refusal: null,
    failure: null,
    begin: () => undefined,
    cancel: () => undefined,
    validate: () => null,
    commit: () => Promise.resolve(true),
    undo: () => Promise.resolve(),
  }) as unknown as CueEditing;

function panel(tab: Tab, editingId: number | null = null) {
  render(
    <SidePanel
      backend={{ port: 1, token: "t" }}
      projectId="p"
      tab={tab}
      onTab={() => undefined}
      editing={editing(editingId)}
      active={0}
      mode="both"
      marks={false}
      languages={[{ code: "zh-CN", name: "Chinese (Simplified)", nativeName: "简体中文", quality: "stable" }]}
      lang="zh-CN"
      onLang={() => undefined}
      experimental={new Set()}
      addable={[]}
      onAddTarget={() => undefined}
      addBlocked={null}
      onMakeSummary={() => undefined}
      summaryBlocked={null}
      failed={new Map<number, FailedKind>([[2, "english"]])}
      retranslate={{ run: { kind: "idle" }, blocked: null, onLines: () => undefined, onCancel: () => undefined }}
      summary={"# 摘要\n\n- [00:01] 第一章\n"}
      summaryDegraded={false}
      exports={[]}
      actions={[]}
      library={null}
      batch={null}
      batchBadge={null}
      status={null}
      onStatus={() => undefined}
      onSeekCue={() => undefined}
      onSeekSeconds={() => undefined}
    />,
  );
}

function player(shown: readonly Cue[] = cues) {
  const props: ComponentProps<typeof Player> = {
    backend: { port: 1, token: "t" },
    projectId: "p",
    videoPath: "C:/invented/talk.mp4",
    source: { lang: "ja", keepScript: false },
    settings: DEFAULTS,
    onSettings: () => undefined,
    languages: [{ code: "zh-CN", name: "Chinese (Simplified)", nativeName: "简体中文", quality: "stable" }],
    lang: "zh-CN",
    onLang: () => undefined,
    experimental: new Set(),
    addable: [],
    onAddTarget: () => undefined,
    addBlocked: null,
    openTab: "cues",
    onMakeSummary: () => undefined,
    summaryBlocked: null,
    failures: { failed: [2], english: [2] },
    loaded: { cues: shown, editedIds: [] },
    notice: null,
    playback: { positionS: 0, durationS: 3, offsetMs: 0 },
    hasPrevVideo: false,
    hasNextVideo: false,
    onStep: () => undefined,
    library: null,
    batch: null,
    batchBadge: null,
    batchRequest: 0,
  };
  render(<Player {...props} />);
}

function underVideoAt(seconds: number) {
  const video = screen.getByTestId("video") as HTMLVideoElement;
  video.currentTime = seconds;
  fireEvent(video, new Event("seeked"));
  const line = screen.getByTestId("subtitle").querySelector('p[data-lang="zh"]');
  return [line?.textContent, line?.getAttribute("lang")];
}

const translationOf = (n: number) => screen.getByTestId(`cue-${n}`).querySelector(".zh")?.getAttribute("lang");

beforeAll(() => {
  const media = (name: string, value: () => unknown) => Object.defineProperty(HTMLMediaElement.prototype, name, { configurable: true, value });
  media("play", () => Promise.resolve());
  media("pause", () => undefined);
  media("load", () => undefined);
  media("requestVideoFrameCallback", () => 1);
  media("cancelVideoFrameCallback", () => undefined);
  Element.prototype.scrollIntoView = () => undefined;
});

afterEach(cleanup);

describe("translated text carries its language", () => {
  it("marks each translation line of the cue list with the target language", () => {
    panel("cues");
    expect(translationOf(1)).toBe("zh-CN");
    expect(screen.getByTestId("cue-1").querySelector(".src")?.getAttribute("lang")).toBe("ja");
  });

  it("marks the English shown for a failed cue as English, and the speaker's own words kept in a cue as theirs", () => {
    panel("cues");
    expect(translationOf(2)).toBe("en");
    expect(translationOf(3)).toBe("ja");
  });

  it("marks the text box of the editor with the target language and the line above it with the spoken one", () => {
    panel("cues", 1);
    expect(screen.getByTestId("edit-text").getAttribute("lang")).toBe("zh-CN");
    expect(screen.getByTestId("edit-source").getAttribute("lang")).toBe("ja");
  });

  it("marks the summary with the target language", () => {
    panel("summary");
    expect(screen.getByTestId("summary").getAttribute("lang")).toBe("zh-CN");
  });

  it("gives the line under the video the language of the text it shows, as the cue list does", () => {
    player();
    expect(underVideoAt(0.5)).toEqual(["你好。", "zh-CN"]);
    expect(underVideoAt(1.5)).toEqual(["Thank you.", "en"]);
    expect(underVideoAt(2.5)).toEqual(["さようなら。", "ja"]);
  });

  it("shows under the video the screen of a long translation whose time it is, and the whole of it in the cue list", () => {
    const screens = [
      { startMs: 0, endMs: 600, zh: "The first screen" },
      { startMs: 600, endMs: 1000, zh: "and the second" },
    ];
    player([{ id: 1, startMs: 0, endMs: 1000, src: "こんにちは。", lang: "ja", zh: "The first screen and the second", screens }]);
    expect(underVideoAt(0.1)[0]).toBe("The first screen");
    expect(underVideoAt(0.8)[0]).toBe("and the second");
    expect(screen.getByTestId("cue-1").querySelector(".zh")?.textContent).toBe("The first screen and the second");
  });
});
