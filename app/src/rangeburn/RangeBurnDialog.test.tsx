// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { type ReactNode, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Cue } from "../player/cues";
import { RangeBurnDialog } from "./RangeBurnDialog";
import type { TimeRange } from "./timeline";

const CUES: Cue[] = [
  { id: 1, startMs: 61_000, endMs: 64_000, src: "Hello", lang: "en", zh: "你好" },
  { id: 2, startMs: 95_000, endMs: 99_000, src: "Again", lang: "en", zh: "再一次" },
];

const behind = vi.fn();
const onClose = vi.fn();
const onExport = vi.fn((_range: TimeRange) => Promise.resolve());

function dialog(busy = false, status: ReactNode = null) {
  return (
    <RangeBurnDialog
      backend={{ port: 1, token: "t" }}
      projectId="p"
      src="video.mp4"
      durationMs={600_000}
      positionMs={83_000}
      cues={CUES}
      offsetMs={0}
      lang="zh-TW"
      mode="both"
      zhFirst
      color="#ffffff"
      failed={new Map()}
      look={() => ({ mode: "both", zhFirst: true, sizeRatio: 0.05, color: "#ffffff" })}
      busy={busy}
      status={status}
      onExport={onExport}
      onClose={onClose}
    />
  );
}

function open(busy = false) {
  render(dialog(busy));
  return screen.getByTestId("range-burn");
}

function WithMessage() {
  const [shown, setShown] = useState(true);
  return dialog(
    false,
    shown ? (
      <button type="button" data-testid="toast-action" onClick={() => setShown(false)}>
        Open folder
      </button>
    ) : null,
  );
}

const value = (id: string) => (screen.getByTestId(id) as HTMLInputElement).value;
const handleAt = (edge: "in" | "out") => Number(screen.getByTestId(`rb-handle-${edge}`).getAttribute("aria-valuenow"));
const key = (target: Element, name: string, extra: Partial<KeyboardEventInit> = {}) => fireEvent.keyDown(target, { key: name, ...extra });

beforeEach(() => {
  vi.stubGlobal("fetch", () => Promise.resolve(new Response(JSON.stringify({ frame_rate: 25, size_bytes: 600_000_000 }), { status: 200 })));
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  Object.defineProperty(HTMLElement.prototype, "clientWidth", { configurable: true, get: () => 1000 });
  HTMLVideoElement.prototype.requestVideoFrameCallback = () => 1;
  HTMLVideoElement.prototype.cancelVideoFrameCallback = () => undefined;
  HTMLVideoElement.prototype.pause = () => undefined;
  HTMLCanvasElement.prototype.getContext = () => null;
  window.addEventListener("keydown", behind);
});

afterEach(() => {
  window.removeEventListener("keydown", behind);
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("the range picker", () => {
  it("opens on thirty seconds from where the player was, with the size it will about be", async () => {
    open();
    await act(() => Promise.resolve());
    expect(value("rb-in")).toBe("1:23.000");
    expect(value("rb-out")).toBe("1:53.000");
    expect(value("rb-length")).toBe("0:30.000");
    expect([handleAt("in"), handleAt("out")]).toEqual([83_000, 113_000]);
    expect(screen.getByTestId("rb-note").textContent).toBe("長度 0:30.000，大約 30.0 MB");
  });

  it("keeps its keys from the player behind it and closes on Escape", () => {
    const dialog = open();
    key(dialog, "i");
    key(dialog, "ArrowRight");
    key(dialog, " ");
    expect(behind).not.toHaveBeenCalled();
    key(dialog, "Escape");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("leaves a time field on Escape, dropping what was typed, and only the next Escape closes the dialog", () => {
    const dialog = open();
    const end = screen.getByTestId("rb-out");
    end.focus();
    fireEvent.change(end, { target: { value: "1:10" } });
    key(end, "Escape");
    expect(onClose).not.toHaveBeenCalled();
    expect(value("rb-out")).toBe("1:53.000");
    expect(handleAt("out")).toBe(113_000);
    expect(screen.getByTestId("rb-note").getAttribute("data-error")).toBe("false");
    expect(document.activeElement).toBe(dialog);
    key(dialog, "Escape");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("keeps the focus in the dialog when the message button under it goes away, so Escape still closes", () => {
    render(<WithMessage />);
    const root = screen.getByTestId("range-burn");
    const action = screen.getByTestId("toast-action");
    action.focus();
    fireEvent.click(action);
    expect(screen.queryByTestId("toast-action")).toBeNull();
    expect(root.contains(document.activeElement)).toBe(true);
    key(document.activeElement as Element, "Escape");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("leaves the focus on a control outside the dialog, such as a modal above it, when the dialog renders again", () => {
    const { rerender } = render(
      <>
        {dialog()}
        <button type="button" data-testid="modal-above">
          Cancel
        </button>
      </>,
    );
    const above = screen.getByTestId("modal-above");
    above.focus();
    rerender(
      <>
        {dialog(true)}
        <button type="button" data-testid="modal-above">
          Cancel
        </button>
      </>,
    );
    expect(document.activeElement).toBe(above);
  });

  it("marks the start and the end at the playhead with I and O", () => {
    const dialog = open();
    key(dialog, "ArrowRight", { shiftKey: true });
    key(dialog, "ArrowRight");
    key(dialog, "i");
    expect(handleAt("in")).toBe(94_000);
    key(dialog, "ArrowRight", { shiftKey: true });
    key(dialog, "o");
    expect([handleAt("in"), handleAt("out")]).toEqual([94_000, 104_000]);
    expect(screen.getByTestId("rb-said").textContent).toBe("結束 1:44.000");
    key(dialog, "Home");
    expect(screen.getByTestId("rb-clock").textContent).toContain("1:34.000");
  });

  it("moves a focused edge one frame with an arrow, a second with Shift, and says where it is", async () => {
    open();
    await act(() => Promise.resolve());
    const edge = screen.getByTestId("rb-handle-out");
    key(edge, "ArrowLeft");
    expect(handleAt("out")).toBe(112_960);
    key(edge, "ArrowRight", { shiftKey: true });
    expect(handleAt("out")).toBe(113_960);
    expect(screen.getByTestId("rb-said").textContent).toBe("結束 1:53.960");
    expect(screen.getByTestId("rb-clock").textContent).toContain("1:23.000");
  });

  it("takes typed times, and refuses a wrong one with the reason, leaving the range as it was", () => {
    open();
    const end = screen.getByTestId("rb-out");
    fireEvent.change(end, { target: { value: "1:10" } });
    fireEvent.blur(end);
    expect(screen.getByTestId("rb-note").textContent).toBe("結束要在開始之後");
    expect(handleAt("out")).toBe(113_000);
    fireEvent.change(end, { target: { value: "1:2x" } });
    key(end, "Enter");
    expect(screen.getByRole("alert").textContent).toBe("請輸入像 1:23.500 或 1:02:03.500 這樣的時間");
    fireEvent.change(end, { target: { value: "2:05.5" } });
    key(end, "Enter");
    expect(handleAt("out")).toBe(125_500);
    expect(value("rb-length")).toBe("0:42.500");
    const length = screen.getByTestId("rb-length");
    fireEvent.change(length, { target: { value: "0.4" } });
    fireEvent.blur(length);
    expect(screen.getByTestId("rb-note").textContent).toBe("範圍至少要 1 秒");
    fireEvent.change(length, { target: { value: "20:00" } });
    fireEvent.blur(length);
    expect(screen.getByTestId("rb-note").textContent).toBe("影片在 10:00.000 就結束了");
  });

  it("scrolls the timeline with the playhead when a key moves it off the screen, and back for Home", async () => {
    const dialog = open();
    await act(() => Promise.resolve());
    const timeline = screen.getByTestId("rb-timeline");
    const shown = () => {
      const left = Number(timeline.dataset["leftMs"]);
      return { left, right: left + (1000 / Number(timeline.dataset["pxPerSec"])) * 1000 };
    };
    const playhead = () => {
      const [m = 0, ss = 0] = (screen.getByTestId("rb-clock").textContent ?? "").split(" / ")[0]?.split(":").map(Number) ?? [];
      return (m * 60 + ss) * 1000;
    };
    for (let i = 0; i < 12; i++) key(dialog, "ArrowRight", { shiftKey: true });
    expect(playhead()).toBe(203_000);
    expect(shown().left).toBeLessThan(203_000);
    expect(shown().right).toBeGreaterThan(203_000);
    const afterRight = shown();
    key(dialog, "ArrowRight");
    expect(shown().left - afterRight.left).toBeLessThanOrEqual(1000 + 1);
    key(dialog, "Home");
    expect(playhead()).toBe(83_000);
    expect(shown().left).toBeLessThan(83_000);
    expect(shown().right).toBeGreaterThan(83_000);
    key(dialog, "End");
    key(dialog, ".");
    expect(shown().right).toBeGreaterThan(playhead());
    key(dialog, "End");
    for (let i = 0; i < 60; i++) key(dialog, "ArrowLeft", { shiftKey: true });
    expect(playhead()).toBe(0);
    expect(shown().left).toBe(0);
  });

  it("does not export while a typed time is wrong, says why once, and exports again once it is right", async () => {
    open();
    const end = screen.getByTestId("rb-out");
    fireEvent.change(end, { target: { value: "1:10" } });
    fireEvent.blur(end);
    const button = screen.getByTestId("rb-export") as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByTestId("range-burn").textContent?.split("結束要在開始之後")).toHaveLength(2);
    expect(screen.queryByTestId("rb-export-why")).toBeNull();
    expect(button.getAttribute("aria-describedby")).toBe("rb-note");
    fireEvent.click(button);
    await act(() => Promise.resolve());
    expect(onExport).not.toHaveBeenCalled();
    fireEvent.change(end, { target: { value: "2:00" } });
    key(end, "Enter");
    expect(button.disabled).toBe(false);
    expect(button.getAttribute("aria-describedby")).toBeNull();
    fireEvent.click(button);
    await act(() => Promise.resolve());
    expect(onExport).toHaveBeenCalledWith({ startMs: 83_000, endMs: 120_000 });
  });

  it("exports the range once, however often the button is pressed", async () => {
    open();
    const button = screen.getByTestId("rb-export");
    fireEvent.click(button);
    fireEvent.click(button);
    await act(() => Promise.resolve());
    expect(onExport).toHaveBeenCalledTimes(1);
    expect(onExport).toHaveBeenCalledWith({ startMs: 83_000, endMs: 113_000 });
    expect(screen.getByTestId("range-burn").contains(document.activeElement)).toBe(true);
  });

  it("cannot start while another burn runs", () => {
    open(true);
    expect((screen.getByTestId("rb-export") as HTMLButtonElement).disabled).toBe(true);
  });
});
