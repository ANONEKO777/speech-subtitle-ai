import { useCallback, useRef, useState } from "react";
import { type JobView, WAITING } from "../progress/job";

/** The one rerun of speech recognition the window follows. It stays until its end has reached the screen. */
export interface Running {
  readonly projectId: string;
  readonly videoPath: string;
  readonly jobId: string;
  readonly view: JobView;
  readonly cancelling: boolean;
}

export const hasEnded = (view: JobView): boolean => view.kind === "done" || view.kind === "failed" || view.kind === "cancelled";

export function useRerun() {
  const [running, setRunning] = useState<Running | null>(null);
  /** Jobs whose end was dealt with, so a project reply from before the end does not bring one back. */
  const ended = useRef(new Set<string>());
  /** Jobs whose event stream dropped. Opening the video follows one again, and the library list does not by itself. */
  const lost = useRef(new Set<string>());

  const follow = useCallback((projectId: string, videoPath: string, jobId: string) => {
    setRunning((r) => (r?.jobId === jobId ? r : { projectId, videoPath, jobId, view: WAITING, cancelling: false }));
  }, []);
  /** A rerun the library lists, such as one started before the window reloaded. */
  const find = useCallback((projectId: string, videoPath: string, jobId: string) => {
    if (ended.current.has(jobId) || lost.current.has(jobId)) return;
    setRunning((r) => r ?? { projectId, videoPath, jobId, view: WAITING, cancelling: false });
  }, []);
  const report = useCallback((jobId: string, view: JobView) => {
    setRunning((r) => (r?.jobId === jobId ? { ...r, view } : r));
  }, []);
  const cancelling = useCallback((jobId: string, on: boolean) => {
    setRunning((r) => (r?.jobId === jobId ? { ...r, cancelling: on } : r));
  }, []);
  const forget = useCallback((jobId: string) => {
    setRunning((r) => (r?.jobId === jobId ? null : r));
  }, []);

  return { running, ended: ended.current, lost: lost.current, follow, find, report, cancelling, forget };
}
