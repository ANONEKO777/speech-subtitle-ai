// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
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
});
