// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Cue } from "./cues";
import { useActiveCue } from "./useActiveCue";

const cue = (id: number, startMs: number, endMs: number): Cue => ({ id, startMs, endMs, src: `s${id}`, lang: "en", zh: `z${id}` });

/** A paused or playing video of one frame a second, which presents a frame only when `frame()` is called. */
function slowVideo(paused: boolean) {
  const events = new EventTarget();
  let frameCb: ((now: number, frame: { mediaTime: number }) => void) | null = null;
  const raw = {
    paused,
    readyState: 4,
    videoWidth: 640,
    currentTime: 0,
    addEventListener: events.addEventListener.bind(events),
    removeEventListener: events.removeEventListener.bind(events),
    requestVideoFrameCallback: (cb: typeof frameCb) => {
      frameCb = cb;
      return 1;
    },
    cancelVideoFrameCallback: () => {
      frameCb = null;
    },
  };
  /** A seek to `to`: the `seeked` event, then the frame at or before it is presented. */
  const seek = (to: number) =>
    act(() => {
      raw.currentTime = to;
      events.dispatchEvent(new Event("seeked"));
      frameCb?.(0, { mediaTime: Math.floor(to) });
    });
  return { el: raw as unknown as HTMLVideoElement, seek, frame: (t: number) => act(() => frameCb?.(0, { mediaTime: t })) };
}

describe("a click on a cue of a paused video with few frames", () => {
  it("shows that cue although the frame on screen began before it", () => {
    const v = slowVideo(true);
    const cues = [cue(1, 1000, 1400), cue(2, 2400, 2900)];
    const ref = { current: v.el };
    const { result } = renderHook(() => useActiveCue(ref, cues).cue);
    v.seek(2.45);
    expect(result.current).toBe(1);
  });

  it("shows the clicked one of two touching cues", () => {
    const v = slowVideo(true);
    const cues = [cue(1, 1000, 2400), cue(2, 2400, 2900)];
    const ref = { current: v.el };
    const { result } = renderHook(() => useActiveCue(ref, cues).cue);
    v.seek(2.45);
    expect(result.current).toBe(1);
    v.seek(1.05);
    expect(result.current).toBe(0);
  });

  it("looks the playhead up with the subtitle offset", () => {
    const v = slowVideo(true);
    const cues = [cue(1, 1000, 2400), cue(2, 2400, 2900)];
    const ref = { current: v.el };
    const { result } = renderHook(() => useActiveCue(ref, cues, 500).cue);
    v.seek(2.95);
    expect(result.current).toBe(1);
  });

  it("keeps following the presented frame while the video plays", () => {
    const v = slowVideo(false);
    const cues = [cue(1, 1000, 2400), cue(2, 2400, 2900)];
    const ref = { current: v.el };
    const { result } = renderHook(() => useActiveCue(ref, cues).cue);
    v.seek(2.45);
    expect(result.current).toBe(0);
    v.frame(2.5);
    expect(result.current).toBe(1);
  });
});
