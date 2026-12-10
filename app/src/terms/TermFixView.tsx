import { LoaderCircle, X } from "lucide-react";
import { useEffect, useMemo } from "react";
import type { Backend } from "../api/client";
import { useT } from "../i18n/I18nProvider";
import { word } from "../i18n/notice";
import type { Cue } from "../player/cues";
import type { JobView } from "../progress/job";
import { useJob } from "../progress/useJob";
import { TermFixPanel } from "./TermFixPanel";
import type { TermFix } from "./useTermFix";

/** Follows the correction job and hands each view to the hook. Keyed by the job, so a view is never that of an earlier one. */
function Follower({ backend, jobId, onView }: { backend: Backend; jobId: string; onView: (jobId: string, view: JobView) => void }) {
  const view = useJob(backend, jobId);
  useEffect(() => {
    onView(jobId, view);
  }, [jobId, view, onView]);
  return null;
}

interface Props {
  readonly backend: Backend;
  readonly fix: TermFix;
  readonly cues: readonly Cue[];
  readonly onSeek: (cue: Cue) => void;
}

/** What the side column shows of a correction: its progress with a cancel while it runs, the reason when it failed, and the review once it has made one. */
export function TermFixView({ backend, fix, cues, onSeek }: Props) {
  const { t, locale } = useT();
  const { run, report, error } = fix;
  const percent = run?.view.kind === "running" ? Math.round(run.view.overall * 100) : 0;
  /* the texts on screen, not the array, so a render that keeps them asks nothing */
  const shown = useMemo(() => cues.map((c) => `${c.id}\t${c.zh}`).join("\n"), [cues]);
  const { refresh } = fix;
  useEffect(() => {
    refresh();
  }, [shown, refresh]);
  return (
    <>
      {run && (
        <>
          <Follower key={run.jobId} backend={backend} jobId={run.jobId} onView={fix.follow} />
          <div className="term-fix-run" role="status" data-testid="term-fix-run">
            <div className="term-fix-run-head">
              <LoaderCircle className="icon spin" aria-hidden />
              <span>{run.view.kind === "waiting" ? t("terms.fix.waiting") : t("terms.fix.running", { percent })}</span>
              <button type="button" className="ghost" data-testid="term-fix-cancel" disabled={run.cancelling} onClick={fix.cancel}>
                <X className="icon" aria-hidden />
                {run.cancelling ? t("terms.fix.cancelling") : t("common.cancel")}
              </button>
            </div>
            <div className="bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
              <div className="bar-fill" style={{ width: `${percent}%` }} />
            </div>
          </div>
        </>
      )}
      {error && (
        <p className="term-fix-error" role="alert" data-testid="term-fix-error">
          <span>{t("terms.fix.failed", { reason: word(error, locale) })}</span>
          <button type="button" className="ghost icon-button" aria-label={t("common.close")} onClick={fix.clearError}>
            <X className="icon" aria-hidden />
          </button>
        </p>
      )}
      {report && !run && <TermFixPanel report={report} cues={cues} onSeek={onSeek} onUndo={fix.undo} onRedo={fix.redo} onDone={fix.dismiss} acting={fix.acting} />}
    </>
  );
}
