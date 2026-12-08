import { useEffect, useState } from "react";
import { type Backend, fetchSummary, fetchSummaryState } from "../api/client";

export interface Summary {
  /** Null when that language has none. */
  readonly text: string | null;
  readonly degraded: boolean;
  /** There is none because making it failed. */
  readonly failed: boolean;
}

/** The summary of `lang`: undefined while loading. It is read again when `cues` is a new object, as the project may have been replaced. */
export function useSummary(backend: Backend, projectId: string, lang: string, cues?: object): Summary | undefined {
  const [loaded, setLoaded] = useState<{ key: string; summary: Summary } | null>(null);
  const key = `${projectId}:${lang}`;
  useEffect(() => {
    let current = true;
    Promise.all([fetchSummary(backend, projectId, lang), fetchSummaryState(backend, projectId, lang).catch(() => ({ degraded: false, failed: false }))])
      .then(([text, state]) => current && setLoaded({ key, summary: { text, degraded: text !== null && state.degraded, failed: text === null && state.failed } }))
      .catch(() => current && setLoaded({ key, summary: { text: null, degraded: false, failed: false } }));
    return () => {
      current = false;
    };
  }, [backend, projectId, lang, key, cues]);
  return loaded?.key === key ? loaded.summary : undefined;
}
