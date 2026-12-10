import { useCallback, useEffect, useRef, useState } from "react";
import { type Backend, asRecord, cancelJob, eventsUrl, jobEnded, startRetranslate } from "../api/client";
import { useT } from "../i18n/I18nProvider";
import { plainText, said, saidField, word } from "../i18n/notice";
import { IDLE, type Retranslation, outcomeMessage, parseLines, reduceRetranslation } from "./retranslate";

/** Pauses between the tries at reading the saved lines back or asking whether the job ended. When a run of failed tries uses them all the window stays blocked. */
const SETTLE_RETRY_MS = [500, 1000, 2000, 4000];
const RUNNING_POLL_MS = 1000;
const pause = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export interface Retranslating {
  readonly run: Retranslation;
  /** Asks the model for the lines `ids` again. Does nothing while a request is under way. */
  readonly start: (ids: readonly number[]) => void;
  readonly cancel: () => void;
}

/**
 * Translating lines of `lang` again with the model. The backend saves the new texts as a person's
 * correction, and `adopt` then takes them into the edit state as one change undo puts back. `say`
 * hears what happened. Whatever way the job ends, even when the stream to it is lost, the saved lines
 * are read back, and edits stay blocked until that worked so a later edit never writes old lines over
 * the new ones. A change of project or language stops following the job: it still ends and saves,
 * and the cues read afresh show its result.
 */
export function useRetranslate(
  backend: Backend,
  projectId: string,
  lang: string,
  adopt: (ids: readonly number[]) => Promise<void>,
  say: (text: string) => void,
): Retranslating {
  const { t, plural, locale } = useT();
  const [run, setRun] = useState<Retranslation>(IDLE);
  const [scope, setScope] = useState(`${projectId}\n${lang}`);
  if (scope !== `${projectId}\n${lang}`) {
    setScope(`${projectId}\n${lang}`);
    setRun(IDLE);
  }
  const jobId = run.kind === "waiting" || run.kind === "running" ? run.jobId : null;
  const latest = useRef({ adopt, say, t, plural, locale });
  latest.current = { adopt, say, t, plural, locale };
  const runRef = useRef(run);
  runRef.current = run;
  const scopeNow = useRef(scope);
  scopeNow.current = scope;
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const start = useCallback(
    (ids: readonly number[]) => {
      if (run.kind !== "idle" || ids.length === 0) return;
      setRun({ kind: "starting", ids });
      startRetranslate(backend, projectId, lang, ids, t).then(
        (id) => setRun((r) => (r.kind === "starting" ? { kind: "waiting", ids: r.ids, jobId: id, done: 0, cancelling: false } : r)),
        (e: unknown) => {
          setRun(IDLE);
          say(t("retranslate.failed", { reason: word(said(e), locale) }));
        },
      );
    },
    [run.kind, backend, projectId, lang, t, locale, say],
  );

  const cancel = useCallback(() => {
    if (jobId === null) return;
    setRun((r) => (r.kind === "waiting" || r.kind === "running" ? { ...r, cancelling: true } : r));
    void cancelJob(backend, jobId).catch(() => undefined);
  }, [backend, jobId]);

  useEffect(() => {
    if (jobId === null) return;
    const source = new EventSource(eventsUrl(backend, jobId));
    const data = (e: Event): unknown => {
      try {
        return JSON.parse((e as MessageEvent<string>).data);
      } catch {
        return null;
      }
    };
    const { t, plural, locale } = latest.current;
    const failed = (reason: string) => t("retranslate.failed", { reason });
    const asked = (): readonly number[] => (runRef.current.kind === "idle" ? [] : runRef.current.ids);
    const scopeAtStart = scopeNow.current;
    const toSettling = (ids: readonly number[], failed: boolean) =>
      setRun((r) => ({ kind: "settling", ids: r.kind === "idle" || r.kind === "starting" ? ids : r.ids, failed }));
    /**
     * Reads the lines `ids` back, then ends the run with `message`. `over` is false when the job may still
     * be running: the run then keeps showing the job as it was, with cancel working, until it ended.
     */
    const settle = async (ids: readonly number[], message: () => string, over: boolean) => {
      source.close();
      const stopped = () => scopeNow.current !== scopeAtStart || !mounted.current;
      let tries = 0;
      let settling = false;
      for (;;) {
        if (stopped()) return;
        try {
          if (!over) {
            const ended = await jobEnded(backend, jobId);
            tries = 0;
            if (!ended) {
              await pause(RUNNING_POLL_MS);
              continue;
            }
            over = true;
          }
          if (!settling) {
            settling = true;
            toSettling(ids, false);
          }
          await latest.current.adopt(ids);
          break;
        } catch (err) {
          const wait = SETTLE_RETRY_MS[tries++];
          if (wait === undefined) {
            if (stopped()) return;
            toSettling(ids, true);
            latest.current.say(t("retranslate.lost"));
            return;
          }
          await pause(wait);
        }
      }
      if (stopped()) return;
      setRun(IDLE);
      latest.current.say(message());
    };
    for (const name of ["status", "progress"] as const) source.addEventListener(name, (e) => setRun((r) => reduceRetranslation(r, name, data(e))));
    source.addEventListener("done", (e) => {
      const lines = parseLines(data(e));
      const wanted = asked();
      const understood = lines.length === wanted.length;
      const changed = lines.filter((l) => l.result === "changed").map((l) => l.id);
      void settle(understood ? changed : wanted, () => (lines.length === 0 ? t("retranslate.reread") : outcomeMessage(lines, t, plural)), true);
    });
    source.addEventListener("failed", (e) => {
      const o = asRecord(data(e));
      void settle(asked(), () => failed(word(o ? saidField(o, "error") : plainText("unknown error"), locale)), true);
    });
    source.addEventListener("cancelled", () => void settle(asked(), () => t("retranslate.cancelled"), true));
    source.onerror = () => void settle(asked(), () => t("retranslate.lostRead"), false);
    return () => source.close();
  }, [backend, jobId]);

  return { run, start, cancel };
}
