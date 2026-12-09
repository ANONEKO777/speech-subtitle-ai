import { type RefObject, useEffect, useState } from "react";
import { flushSync } from "react-dom";
import { watchAudioClock } from "./audioClock";
import { type Cue, cueAt } from "./cues";
import { cueTime } from "./transport";

export interface Showing {
  /** Index of the cue showing, or -1. */
  readonly cue: number;
  /** Index into that cue's `screens` of the one showing, or -1 when it has none. */
  readonly screen: number;
}

const showingAt = (cues: readonly Cue[], timeMs: number): Showing => {
  const cue = cueAt(cues, timeMs);
  const screens = cues[cue]?.screens;
  return { cue, screen: screens ? cueAt(screens, timeMs) : -1 };
};

/**
 * What shows in the video frame on screen. The browser calls back once per
 * presented frame with that frame's own timestamp, so the subtitle changes with the frame it
 * belongs to. The update is flushed inside the callback so it lands in the same composited frame.
 * `seeked` covers a paused video. A paused video is looked up at the playhead, not at the frame: after a seek the
 * frame at or before the playhead is presented, and with few frames a second it began before the cue that was
 * clicked. A file with no picture (an mp3) presents no
 * frames at all, so its clock is read on every display refresh. A subtitle `offsetMs` late is looked up at the
 * earlier time.
 */
export function useActiveCue(video: RefObject<HTMLVideoElement | null>, cues: readonly Cue[], offsetMs = 0): Showing {
  const [showing, setShowing] = useState<Showing>({ cue: -1, screen: -1 });
  useEffect(() => {
    const el = video.current;
    if (!el) return;
    const at = (seconds: number) => {
      const next = showingAt(cues, cueTime(Math.round(seconds * 1000), offsetMs));
      setShowing((was) => (was.cue === next.cue && was.screen === next.screen ? was : next));
    };
    const show = (seconds: number) => flushSync(() => at(seconds));
    let handle = 0;
    const onFrame: VideoFrameRequestCallback = (_now, frame) => {
      show(el.paused ? el.currentTime : frame.mediaTime);
      handle = el.requestVideoFrameCallback(onFrame);
    };
    const onSeeked = () => show(el.currentTime);
    at(el.currentTime);
    handle = el.requestVideoFrameCallback(onFrame);
    el.addEventListener("seeked", onSeeked);
    const stopClock = watchAudioClock(el, show);
    return () => {
      stopClock();
      el.cancelVideoFrameCallback(handle);
      el.removeEventListener("seeked", onSeeked);
    };
  }, [video, cues, offsetMs]);
  return showing;
}
