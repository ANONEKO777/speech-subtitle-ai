// @vitest-environment jsdom
/** What the window does for a Chinese video: its lines say which characters they are in, and the keep-characters switch travels with the batch. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LanguageSet } from "../api/client";
import { type Detection, hintFor } from "../api/detect";
import { sourceHtmlLang } from "../api/sourceLang";
import { AddDialog, rowsFor } from "../batch/AddDialog";
import { CueEditor } from "../editor/CueEditor";
import { pluralZhTW, tZhTW } from "../i18n";
import { SourceBar } from "../import/SourceBar";
import { failureSummary } from "./failures";
import { SpokenLang } from "./spokenLang";

vi.mock("../import/useDetections", () => ({ useDetections: () => new Map(), heardOf: () => "failed" }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const cue = { id: 1, startMs: 0, endMs: 1000, src: "我們開發軟件。", lang: "zh", zh: "We make software." };
const hooks = { validate: () => null, refusal: null, onCommit: () => Promise.resolve(true), onCancel: () => undefined, onRetranslate: () => undefined, retranslateBlocked: null };

describe("the lang of a line in the speaker's words", () => {
  it.each([
    [false, "zh-Hant"],
    [true, "zh"],
  ])("with the characters kept: %s", (keep, lang) => {
    render(
      <SpokenLang.Provider value={(code) => sourceHtmlLang(code, keep)}>
        <CueEditor cue={cue} hooks={hooks} marks={false} targetLang="en" />
      </SpokenLang.Provider>,
    );
    const line = screen.getByTestId("edit-source");
    expect([line.getAttribute("lang"), line.getAttribute("data-cue-lang")]).toEqual([lang, "zh"]);
  });

  it("is left alone for other languages", () => {
    expect([sourceHtmlLang("ja", false), sourceHtmlLang("en", true)]).toEqual(["ja", "en"]);
  });
});

describe("the failure note", () => {
  const open = new Map([[1, "empty" as const]]);
  const say = { t: tZhTW, plural: pluralZhTW };

  it("names Chinese for a Chinese video and Japanese for the others", () => {
    expect(failureSummary(open, "English", say, "zh")).toContain("夾雜中文");
    expect(failureSummary(open, "English", say, "ja")).toContain("夾雜日文");
  });
});

describe("the keep-characters switch", () => {
  const bar = { playing: false, busy: false, unavailable: {}, onSourceLang: () => undefined, keepScript: false, found: undefined, experimentalPick: false };

  it("is under the toolbar for Chinese only", () => {
    const onKeepScript = vi.fn();
    const { rerender } = render(<SourceBar {...bar} sourceLang="zh" onKeepScript={onKeepScript} />);
    fireEvent.click(screen.getByTestId("keep-script"));
    expect(onKeepScript).toHaveBeenCalledWith(true);
    rerender(<SourceBar {...bar} sourceLang="ja" onKeepScript={onKeepScript} />);
    expect(screen.queryByTestId("keep-script")).toBeNull();
  });

  const languages: LanguageSet = { defaultCode: "zh-TW", languages: [], unavailable: {}, targets: {} };
  const queued = async (source: "zh" | "en", on: boolean) => {
    const fetchImpl = vi.fn((_url: string, _init?: RequestInit) => Promise.resolve(new Response(JSON.stringify({ added: [], skipped: [] }))));
    vi.stubGlobal("fetch", fetchImpl);
    render(<AddDialog backend={{ port: 1, token: "t" }} languages={languages} initial={rowsFor(["D:/a.mp4"], ["en"], source)} onClose={() => undefined} onAdded={() => undefined} />);
    if (on) fireEvent.click(screen.getByTestId("keep-script"));
    fireEvent.click(screen.getByTestId("add-submit"));
    await waitFor(() => expect(fetchImpl).toHaveBeenCalled());
    return JSON.parse(String(fetchImpl.mock.calls[0]?.[1]?.body)) as { options?: object };
  };

  it("travels with a batch that has a Chinese video", async () => {
    expect((await queued("zh", true)).options).toMatchObject({ keep_script: true });
  });

  it("is not sent when it is off", async () => {
    expect((await queued("zh", false)).options).not.toHaveProperty("keep_script");
  });

  it("is not offered for a batch with no Chinese video", async () => {
    expect((await queued("en", false)).options).not.toHaveProperty("keep_script");
    expect(screen.queryByTestId("keep-script")).toBeNull();
  });
});

describe("a guess that the video is Chinese", () => {
  const guess: Detection = { detected: "zh", suggested: "zh", mixedUnavailable: null, confidence: 1, sure: true, ja: 0, en: 0 };

  it("is told to a person who picked mixed, which does not cover Chinese", () => {
    expect(hintFor(guess, "ja+en", {})?.switchTo).toBe("zh");
    expect(hintFor({ ...guess, detected: "ja", suggested: "ja" }, "ja+en", {})).toBeNull();
  });
});
