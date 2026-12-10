import { useCallback, useEffect, useRef, useState } from "react";
import { type Backend, cancelJob, fetchProject } from "../api/client";
import { type FixReport, dismissFixReport, fetchFixReport, redoFixes, startTermFix, undoFixes } from "../api/termLists";
import { useT } from "../i18n/I18nProvider";
import { type Said, plainText, said } from "../i18n/said";
import { type JobView, WAITING } from "../progress/job";

/** The correction that is running: the job, the language it works on, and how far it is. */
export interface FixRun {
  readonly jobId: string;
  readonly lang: string;
  readonly view: JobView;
  readonly cancelling: boolean;
}

export interface TermFix {
  /** What the last correction of the shown language did, until the person is done with it. */
  readonly report: FixReport | null;
  readonly run: FixRun | null;
  /** The last request that failed, in words. */
  readonly error: Said | null;
  /** An undo or a redo is on its way. */
  readonly acting: boolean;
  readonly start: () => void;
  readonly cancel: () => void;
  readonly undo: (ids: readonly number[]) => void;
  readonly redo: (ids: readonly number[]) => void;
  readonly dismiss: () => void;
  readonly clearError: () => void;
  /** Read the review again, as after the cues on screen changed: a translation with lists on writes one, and an edit changes the state of a fix. */
  readonly refresh: () => void;
  /** The follower of the running job reports its view here. */
  readonly follow: (jobId: string, view: JobView) => void;
}

const ENDED = new Set(["done", "failed", "cancelled"]);

/**
 * Correcting the shown translation with the term lists the project has on: the job, its review and the undo of each
 * fix. `onCuesChanged` is called with the language whose cues the backend changed (a finished correction, an undo, a
 * redo), so the player reads them again. The review of a language is read when the project or the language changes,
 * so it is there again after a restart, and a correction still running when the project opens is followed.
 */
export function useTermFix(backend: Backend | null, projectId: string | null, lang: string | null, onCuesChanged: (lang: string) => void): TermFix {
  const { t } = useT();
  const [report, setReport] = useState<FixReport | null>(null);
  const [run, setRun] = useState<FixRun | null>(null);
  const [error, setError] = useState<Said | null>(null);
  const [acting, setActing] = useState(false);
  const now = useRef({ projectId, lang, onCuesChanged, run });
  now.current = { projectId, lang, onCuesChanged, run };
  const ended = useRef(new Set<string>());

  useEffect(() => {
    setReport(null);
    setError(null);
    if (!backend || projectId === null || lang === null) return;
    let alive = true;
    fetchFixReport(backend, projectId, lang).then(
      (found) => alive && setReport(found),
      () => undefined,
    );
    return () => {
      alive = false;
    };
  }, [backend, projectId, lang]);

  useEffect(() => {
    setRun(null);
    if (!backend || projectId === null) return;
    let alive = true;
    fetchProject(backend, projectId).then(
      (project) => {
        const target = project.activeJobLangs?.target ?? now.current.lang;
        if (alive && project.activeJobKind === "term_fix" && project.activeJob !== null && target !== null && !ended.current.has(project.activeJob)) {
          setRun({ jobId: project.activeJob, lang: target, view: WAITING, cancelling: false });
        }
      },
      () => undefined,
    );
    return () => {
      alive = false;
    };
  }, [backend, projectId]);

  const start = useCallback(() => {
    if (!backend || projectId === null || lang === null || now.current.run !== null) return;
    setError(null);
    startTermFix(backend, projectId, lang).then(
      (jobId) => setRun({ jobId, lang, view: WAITING, cancelling: false }),
      (e: unknown) => setError(said(e)),
    );
  }, [backend, projectId, lang]);

  const cancel = useCallback(() => {
    const running = now.current.run;
    if (!backend || running === null) return;
    setRun((r) => (r?.jobId === running.jobId ? { ...r, cancelling: true } : r));
    cancelJob(backend, running.jobId).catch(() => setRun((r) => (r?.jobId === running.jobId ? { ...r, cancelling: false } : r)));
  }, [backend]);

  const follow = useCallback(
    (jobId: string, view: JobView) => {
      if (!ENDED.has(view.kind)) {
        setRun((r) => (r?.jobId === jobId ? { ...r, view } : r));
        return;
      }
      const finished = now.current.run;
      if (ended.current.has(jobId) || finished?.jobId !== jobId) return;
      ended.current.add(jobId);
      setRun(null);
      if (view.kind === "failed") setError(view.disconnected ? plainText(t("errors.backendLost")) : view.error);
      if (view.kind !== "done" || !backend || projectId === null) return;
      fetchFixReport(backend, projectId, finished.lang).then(
        (found) => {
          if (now.current.lang === finished.lang) setReport(found);
          now.current.onCuesChanged(finished.lang);
        },
        (e: unknown) => setError(said(e)),
      );
    },
    [backend, projectId, t],
  );

  const act = useCallback(
    (ask: typeof undoFixes, ids: readonly number[]) => {
      if (!backend || projectId === null || lang === null) return;
      setActing(true);
      setError(null);
      ask(backend, projectId, lang, ids)
        .then(
          (found) => {
            setReport(found);
            now.current.onCuesChanged(lang);
          },
          (e: unknown) => setError(said(e)),
        )
        .finally(() => setActing(false));
    },
    [backend, projectId, lang],
  );
  const undo = useCallback((ids: readonly number[]) => act(undoFixes, ids), [act]);
  const redo = useCallback((ids: readonly number[]) => act(redoFixes, ids), [act]);

  const clearError = useCallback(() => setError(null), []);
  const refresh = useCallback(() => {
    if (!backend || projectId === null || lang === null) return;
    fetchFixReport(backend, projectId, lang).then(
      (found) => now.current.projectId === projectId && now.current.lang === lang && setReport(found),
      () => undefined,
    );
  }, [backend, projectId, lang]);
  const dismiss = useCallback(() => {
    if (!backend || projectId === null || lang === null) return;
    dismissFixReport(backend, projectId, lang).then(
      () => setReport(null),
      (e: unknown) => setError(said(e)),
    );
  }, [backend, projectId, lang]);

  return { report, run, error, acting, start, cancel, undo, redo, dismiss, clearError, refresh, follow };
}
