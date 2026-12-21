// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { tZhTW } from "../i18n";
import { BatchPanel } from "./BatchPanel";
import { EMPTY_BATCH, type BatchItem } from "./model";

afterEach(cleanup);

describe("a queued video that is broken", () => {
  it("is said in plain words, with the tool's output under the details", () => {
    const detail = "moov atom not found";
    const message = `ffprobe could not read fake.mp4: ${detail}`;
    const failed = {
      id: "a",
      videoPath: "C:/invented/fake.mp4",
      lang: "zh-TW",
      sourceLang: "en",
      state: "failed",
      step: null,
      progress: 0,
      etaS: null,
      attempts: 1,
      error: { text: message, notices: [{ code: "audio.probeFailed", params: { video: "fake.mp4", detail }, message }] },
    } as unknown as BatchItem;

    render(<BatchPanel backend={{ port: 1, token: "t" }} batch={{ ...EMPTY_BATCH, loaded: true, items: [failed] }} languages={[]} onOpen={() => undefined} onAdd={() => undefined} onError={() => undefined} />);

    expect(screen.getByTestId("qerror-message-a").textContent).toBe(tZhTW("errors.mediaUnreadable", { file: "fake.mp4" }));
    expect(screen.getByTestId("qerror-a").querySelector("details")?.textContent).toContain(detail);
  });

  it("offers Settings when a component is missing, and not for an unreadable video", () => {
    const row = (id: string, code: string, params: Record<string, string>, message: string) =>
      ({
        id,
        videoPath: `C:/invented/${id}.mp4`,
        lang: "zh-TW",
        sourceLang: "en",
        state: "failed",
        step: null,
        progress: 0,
        etaS: null,
        attempts: 1,
        error: { text: message, notices: [{ code, params, message }] },
      }) as unknown as BatchItem;
    const items = [
      row("a", "resolve.modelMissing", { engine: "Qwen3-ASR", path: "C:/m/asr.gguf" }, "Qwen3-ASR model not found: C:/m/asr.gguf"),
      row("b", "audio.probeFailed", { video: "b.mp4", detail: "moov atom not found" }, "ffprobe could not read b.mp4: moov atom not found"),
    ];
    const onSettings = vi.fn();
    render(<BatchPanel backend={{ port: 1, token: "t" }} batch={{ ...EMPTY_BATCH, loaded: true, items }} languages={[]} onOpen={() => undefined} onAdd={() => undefined} onError={() => undefined} onSettings={onSettings} />);

    fireEvent.click(screen.getByTestId("qerror-settings-a"));
    expect(onSettings).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("qerror-settings-a").textContent).toBe(tZhTW("errors.openSettings"));
    expect(screen.queryByTestId("qerror-settings-b")).toBeNull();
  });
});
