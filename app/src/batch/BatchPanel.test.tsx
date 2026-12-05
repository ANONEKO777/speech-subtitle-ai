// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { tZhTW } from "../i18n";
import { BatchPanel } from "./BatchPanel";
import { EMPTY_BATCH, type Batch, type BatchItem, parseItem } from "./model";

const reorder = vi.fn<(ids: readonly string[]) => Promise<unknown>>();
vi.mock("./api", async (orig) => ({
  ...(await orig<typeof import("./api")>()),
  reorderQueue: (_b: unknown, ids: readonly string[]) => reorder(ids),
}));

const backend = { port: 1, token: "t" };
const item = (id: string): BatchItem => ({
  id,
  videoPath: `C:/v/${id}.mp4`,
  lang: "zh-TW",
  sourceLang: "en",
  state: "queued",
  step: null,
  progress: 0,
  etaS: null,
  error: null,
  attempts: 0,
}) as BatchItem;
const batch: Batch = { ...EMPTY_BATCH, loaded: true, items: ["a", "b", "c"].map(item) };

const order = () => [...document.querySelectorAll("li.batch-row")].map((li) => (li as HTMLElement).dataset["rowId"]);

beforeEach(() => {
  reorder.mockResolvedValue(undefined);
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const i = order().indexOf((this as HTMLElement).dataset["rowId"] ?? "");
    return { top: i * 100, bottom: i * 100 + 100, height: 100 } as DOMRect;
  });
  render(<BatchPanel backend={backend} batch={batch} languages={[]} onOpen={() => undefined} onAdd={() => undefined} onError={() => undefined} />);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  reorder.mockReset();
});

const grab = (id: string) => fireEvent.pointerDown(screen.getByTestId(`qdrag-${id}`), { button: 0, clientY: 10 });

describe("dragging a queue row", () => {
  it("sends the new order when the pointer is released away from the handle after a move down", () => {
    grab("a");
    fireEvent.pointerMove(window, { clientY: 250 });
    expect(order()).toEqual(["b", "c", "a"]);
    fireEvent.pointerUp(window, { clientY: 250 });
    expect(reorder).toHaveBeenCalledWith(["b", "c", "a"]);
    expect(document.querySelector("[data-dragging='true']")).toBeNull();
  });

  it("sends the new order for a move up", () => {
    grab("c");
    fireEvent.pointerMove(window, { clientY: -5 });
    fireEvent.pointerUp(window, { clientY: -5 });
    expect(reorder).toHaveBeenCalledWith(["c", "a", "b"]);
  });

  it("goes back to the server order on cancel, with no request", () => {
    grab("a");
    fireEvent.pointerMove(window, { clientY: 250 });
    fireEvent.pointerCancel(window);
    expect(reorder).not.toHaveBeenCalled();
    expect(order()).toEqual(["a", "b", "c"]);
    expect(document.querySelector("[data-dragging='true']")).toBeNull();
  });

  it("sends nothing when the row is dropped where it started", () => {
    grab("b");
    fireEvent.pointerMove(window, { clientY: 140 });
    fireEvent.pointerUp(window, { clientY: 140 });
    expect(reorder).not.toHaveBeenCalled();
  });
});

describe("a failed queue row", () => {
  const onOpen = vi.fn();
  const show = (over: Partial<BatchItem>) => {
    cleanup();
    onOpen.mockReset();
    const items = [{ ...item("a"), state: "failed", error: { text: "summarize: invented", notices: [] }, ...over } as BatchItem];
    render(<BatchPanel backend={backend} batch={{ ...batch, items }} languages={[]} onOpen={onOpen} onAdd={() => undefined} onError={() => undefined} />);
    return screen.getByTestId("qopen-a") as HTMLButtonElement;
  };

  it("opens when its subtitles are finished, and says the summary is missing", () => {
    fireEvent.click(show({ subtitlesSummary: "missing" }));

    expect(onOpen).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("qstate-a").textContent).toBe(tZhTW("batch.state.noSummary"));
    expect(screen.getByTestId("qerror-a").textContent).toContain("summarize: invented");
  });

  it("reads as done, without the old error, once the summary was made", () => {
    expect(show({ subtitlesSummary: "done" }).disabled).toBe(false);
    expect(screen.getByTestId("qstate-a").textContent).toBe(tZhTW("batch.state.done"));
    expect(screen.queryByTestId("qerror-a")).toBeNull();
  });

  it("takes what the service says about its subtitles", () => {
    const raw = { id: "a", video_path: "C:/v/a.mp4", target_lang: "zh-TW", state: "failed" };
    expect(parseItem({ ...raw, subtitles_summary: "missing" })?.subtitlesSummary).toBe("missing");
    expect(parseItem({ ...raw, subtitles_summary: null })?.subtitlesSummary).toBeUndefined();
  });

  it("cannot be opened without finished subtitles", () => {
    expect(show({}).disabled).toBe(true);
    expect(screen.getByTestId("qstate-a").textContent).toBe(tZhTW("batch.state.failed"));
  });
});

describe("a running queue row", () => {
  it("does not start a drag from its disabled handle", () => {
    cleanup();
    const running: Batch = { ...batch, items: [{ ...item("a"), state: "running" } as BatchItem, item("b"), item("c")] };
    render(<BatchPanel backend={backend} batch={running} languages={[]} onOpen={() => undefined} onAdd={() => undefined} onError={() => undefined} />);
    grab("a");
    fireEvent.pointerMove(window, { clientY: 250 });
    fireEvent.pointerUp(window, { clientY: 250 });
    expect(reorder).not.toHaveBeenCalled();
    expect(order()).toEqual(["a", "b", "c"]);
  });
});
