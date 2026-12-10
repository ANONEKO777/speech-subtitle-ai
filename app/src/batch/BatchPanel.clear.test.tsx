// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BatchPanel } from "./BatchPanel";
import { type BatchItem, EMPTY_BATCH } from "./model";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const done = { id: "a", videoPath: "C:/invented/one.mp4", lang: "zh-TW", sourceLang: "en", state: "done", step: null, progress: 1, etaS: null, attempts: 1, error: null } as unknown as BatchItem;

function clear(reply: unknown) {
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify(reply)))));
  const onError = vi.fn();
  render(<BatchPanel backend={{ port: 1, token: "t" }} batch={{ ...EMPTY_BATCH, loaded: true, items: [done] }} languages={[]} onOpen={() => undefined} onAdd={() => undefined} onError={onError} />);
  fireEvent.click(screen.getByTestId("batch-clear"));
  return onError;
}

describe("clearing the finished items", () => {
  it("says once why a finished item stayed", async () => {
    const onError = clear({ removed: [], kept: ["a"] });
    await waitFor(() => expect(onError).toHaveBeenCalledTimes(1));
    expect(onError.mock.calls[0]?.[0]).toBe("有 1 個已完成的項目先留在佇列裡：影片還沒能加入播放清單，App 下次啟動時會再試一次。");
  });

  it("says nothing when everything was removed", async () => {
    const onError = clear({ removed: ["a"], kept: [] });
    await new Promise((r) => setTimeout(r, 100));
    expect(onError).not.toHaveBeenCalled();
  });
});
