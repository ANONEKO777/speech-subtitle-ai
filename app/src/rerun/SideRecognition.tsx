import { History, TriangleAlert } from "lucide-react";
import type { LanguageSet } from "../api/client";
import type { Backup, PendingRerun } from "../api/rerun";
import type { Translate } from "../i18n";
import { useT } from "../i18n/I18nProvider";
import type { Locale } from "../i18n/locale";
import { word } from "../i18n/notice";
import { type JobView, stepLabel } from "../progress/job";
import type { Running } from "./useRerun";
import { dateTime, targetName } from "./words";

/** What the player knows about the recognition of the project on screen. */
export interface RecognitionState {
  /** An earlier recognition made the words, and the person has not dismissed saying so. */
  readonly older: boolean;
  readonly previous: Backup | null;
  readonly pending: PendingRerun | null;
}

interface Props {
  readonly state: RecognitionState;
  /** The rerun of this project, or null. */
  readonly running: Running | null;
  readonly sourceLang: string;
  readonly languages: LanguageSet;
  /** Why a rerun or a put back cannot start now, or null. */
  readonly rerunBlocked: string | null;
  readonly putBackBlocked: string | null;
  readonly onRerun: () => void;
  readonly onPutBack: () => void;
  readonly onDismiss: () => void;
  readonly onCancel: () => void;
}

function stepNow(view: JobView, sourceLang: string, languages: LanguageSet, t: Translate, locale: Locale): string {
  if (view.kind !== "running" || view.step === null) return view.kind === "done" ? "" : t("rerun.progress.waiting");
  const { step, part } = view;
  const lang = part ? targetName(languages, sourceLang, part.lang, locale) : "";
  if (step === "translate" && part) return t("rerun.progress.translating", { lang, part: part.part, parts: part.parts });
  const label = stepLabel(step, lang, t);
  return part && (step === "export" || step === "summarize") ? t("rerun.progress.part", { step: label, lang, part: part.part, parts: part.parts }) : label;
}

function Progress({ running, sourceLang, languages, onCancel }: { running: Running } & Pick<Props, "sourceLang" | "languages" | "onCancel">) {
  const { t, locale } = useT();
  const { view, cancelling } = running;
  const percent = Math.round((view.kind === "done" ? 1 : view.kind === "running" ? view.overall : 0) * 100);
  return (
    <section className="rerun-block rerun-progress" data-testid="rerun-progress" aria-label={t("rerun.progress.title")}>
      <strong>{t("rerun.progress.title")}</strong>
      <p>{t("rerun.progress.keep")}</p>
      <div className="progress-head">
        <span className="step-name" data-testid="rerun-step">
          {stepNow(view, sourceLang, languages, t, locale)}
        </span>
        <span className="percent" data-testid="rerun-percent">
          {percent}%
        </span>
      </div>
      <div className="bar" role="progressbar" aria-label={t("rerun.progress.title")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
        <div className="bar-fill" style={{ width: `${percent}%` }} />
      </div>
      {(view.kind === "waiting" || view.kind === "running") &&
        view.warnings?.map((warning) => (
          <p key={warning.text} className="note warn" role="status">
            <TriangleAlert className="icon" aria-hidden />
            <span>{word(warning, locale)}</span>
          </p>
        ))}
      <p className="rerun-faint">{t("rerun.progress.cancelNote")}</p>
      <div className="rerun-actions">
        <button type="button" className="ghost" data-testid="rerun-cancel" disabled={cancelling} onClick={onCancel}>
          {cancelling ? t("rerun.progress.cancelling") : t("rerun.progress.cancel")}
        </button>
      </div>
    </section>
  );
}

/** The top of the side panel: the rerun under way, or what is left to say about the recognition of this video. */
export function SideRecognition({ state, running, sourceLang, languages, rerunBlocked, putBackBlocked, onRerun, onPutBack, onDismiss, onCancel }: Props) {
  const { t, locale } = useT();
  if (running) return <Progress running={running} sourceLang={sourceLang} languages={languages} onCancel={onCancel} />;
  const { older, previous, pending } = state;
  if (!older && !previous && !pending) return null;
  const stoppedAt = pending?.step ? (pending.step === "translate" ? t("rerun.step.translate") : stepLabel(pending.step, "", t)) : null;
  return (
    <div className="rerun-notices">
      {pending && (
        <section className="rerun-block" data-testid="rerun-stopped" data-state={pending.state}>
          <p>{pending.state === "ready" ? t("rerun.ready.text") : stoppedAt === null ? t("rerun.stopped.plain") : t("rerun.stopped.at", { step: stoppedAt })}</p>
          <div className="rerun-actions">
            <button type="button" data-testid="rerun-continue" disabled={rerunBlocked !== null} title={rerunBlocked ?? undefined} onClick={onRerun}>
              {pending.state === "ready" ? t("rerun.ready.finish") : t("rerun.stopped.continue")}
            </button>
          </div>
        </section>
      )}
      {older && (
        <section className="rerun-block rerun-older" data-testid="older-banner">
          <p>{t("rerun.older.text")}</p>
          <div className="rerun-actions">
            <button type="button" data-testid="older-run" disabled={rerunBlocked !== null} title={rerunBlocked ?? undefined} onClick={onRerun}>
              {t("rerun.older.run")}
            </button>
            <button type="button" className="ghost" data-testid="older-dismiss" onClick={onDismiss}>
              {t("rerun.older.dismiss")}
            </button>
          </div>
        </section>
      )}
      {previous && (
        <section className="rerun-block rerun-backup" data-testid="backup-line">
          <History className="icon" aria-hidden />
          <p>{t("rerun.backup.line", { date: dateTime(previous.madeAtMs, locale) })}</p>
          <button type="button" className="ghost" data-testid="put-back" disabled={putBackBlocked !== null} title={putBackBlocked ?? undefined} onClick={onPutBack}>
            {t("rerun.backup.action")}
          </button>
        </section>
      )}
    </div>
  );
}
