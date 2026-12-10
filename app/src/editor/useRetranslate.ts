import { useCallback, useEffect, useRef, useState } from "react";
import { type Backend, asRecord, cancelJob, eventsUrl, startRetranslate } from "../api/client";
import { useT } from "../i18n/I18nProvider";
import { plainText, said, saidField, word } from "../i18n/notice";
import { IDLE, type Retranslation, outcomeMessage, parseLines, reduceRetranslation } from "./retranslate";

export interface Retranslating {
  readonly run: Retranslation;
  /** Asks the model for the lines `ids` again. Does nothing while a request is under way. */
  readonly start: (ids: readonly number[]) => void;
  readonly cancel: () => void;
}

/**
 * Translating lines of `lang` again with the model. The backend saves the new texts as a person's
 * correction, and `adopt` then takes them into the edit state as one change undo puts back. `say`
 * hears what happened. A change of project or language stops following the job: it still ends
 * and saves, and the cues read afresh show its result.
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
    const end = (message: string) => {
      source.close();
      setRun(IDLE);
      latest.current.say(message);
    };
    for (const name of ["status", "progress"] as const) source.addEventListener(name, (e) => setRun((r) => reduceRetranslation(r, name, data(e))));
    source.addEventListener("done", (e) => {
      source.close();
      const lines = parseLines(data(e));
      const changed = lines.filter((l) => l.result === "changed").map((l) => l.id);
      latest.current.adopt(changed).then(
        () => end(outcomeMessage(lines, t, plural)),
        (err: unknown) => end(failed(word(said(err), locale))),
      );
    });
    source.addEventListener("failed", (e) => {
      const o = asRecord(data(e));
      end(failed(word(o ? saidField(o, "error") : plainText("unknown error"), locale)));
    });
    source.addEventListener("cancelled", () => end(t("retranslate.cancelled")));
    source.onerror = () => end(t("retranslate.lost"));
    return () => source.close();
  }, [backend, jobId]);

  return { run, start, cancel };
}
