import { useCallback, useRef, useState } from "react";
import { ApiError, type Backend, type LanguageSet, type ProjectView, fetchProject } from "../api/client";
import { type RerunPlan, fetchRerunPlan, startRerun } from "../api/rerun";
import { CHINESE, type ProjectSource, SOURCE_LANGS, offered, sourceLabel } from "../api/sourceLang";
import { useT } from "../i18n/I18nProvider";
import { word } from "../i18n/notice";
import { KeepScript } from "../import/KeepScript";
import { SourceOptions } from "../import/ImportPanel";
import { fetchSettings } from "../manage/api";
import type { LlmSaved } from "../manage/types";
import { leavesThisComputer } from "../settings/llm";
import { Dialog } from "./Dialog";
import { useQuestion } from "./useQuestion";
import { dateTime, targetNames } from "./words";

interface Props {
  readonly backend: Backend;
  readonly projectId: string;
  readonly videoName: string;
  readonly languages: LanguageSet;
  /** `unsure` when a start was asked for and no job came back, so one may be running all the same. */
  readonly onClose: (unsure: boolean) => void;
  readonly onStarted: (jobId: string) => void;
}

/** Where the subtitles go when the saved translation model is not on this computer, else null. */
function sentTo(llm: LlmSaved): string | null {
  if (llm.source === "cloud") return llm.cloudUrl;
  return llm.source === "ollama" && leavesThisComputer(llm.ollamaUrl) ? llm.ollamaUrl : null;
}

const same = (a: ProjectSource, b: ProjectSource) => a.lang === b.lang && a.keepScript === b.keepScript;

interface Facts {
  readonly choice: ProjectSource;
  readonly plan: RerunPlan;
  readonly project: ProjectView;
  readonly llm: LlmSaved;
}

/** Everything the dialog says comes from these. */
const told = ({ plan, project, llm }: Facts) => [plan, project.source, [...project.translatedLangs].sort(), project.previous, project.pendingRerun, sentTo(llm)];

/** Says what running recognition again will make and replace, and starts it only on the person's word. */
export function RerunDialog({ backend, projectId, videoName, languages, onClose, onStarted }: Props) {
  const { t, locale } = useT();
  /** Null until the person picks: then the settings of an unfinished run, else the project's own. */
  const [picked, setChoice] = useState<ProjectSource | null>(null);
  const read = useCallback(async (): Promise<Facts> => {
    const own = async () => {
      const project = await fetchProject(backend, projectId);
      return project.pendingRerun?.source ?? project.source;
    };
    const choice = picked ?? (await own());
    /* the plan first, so that the project read after it is no older than the plan */
    const plan = await fetchRerunPlan(backend, projectId, choice, t);
    const [project, settings] = await Promise.all([fetchProject(backend, projectId), fetchSettings(backend)]);
    if (project.activeJob !== null) throw new ApiError(409, t("errors.jobRunning"));
    return { choice, plan, project, llm: settings.llm };
  }, [backend, projectId, picked, t]);
  const { facts, latest, refusal, changed, busy, confirm } = useQuestion(read, told);

  const choice = picked ?? latest?.choice ?? null;
  const project = latest?.project;
  const unavailable = choice ? languages.unavailable[offered(choice.lang) ?? "en"] : undefined;
  const pending = project?.pendingRerun ?? null;

  /* going back to a language restores its saved setting, so an unfinished run can still be taken up */
  const pickLang = (lang: string) => {
    const saved = [pending?.source, project?.source].find((s) => s?.lang === lang);
    setChoice({ lang, keepScript: saved?.keepScript ?? false });
  };
  /** Languages whose only subtitles are in the backup that a successful run deletes. */
  const onlyInBackup = project?.previous?.langs.filter((code) => !project.translatedLangs.includes(code)) ?? [];
  const address = facts ? sentTo(facts.llm) : null;

  const unsure = useRef(false);
  const start = () =>
    confirm(async (now) => {
      unsure.current = true;
      onStarted(await startRerun(backend, projectId, now.choice, t));
    });

  return (
    <Dialog
      title={t("rerun.dialog.title")}
      testid="rerun-dialog"
      busy={busy}
      onClose={() => onClose(unsure.current)}
      confirm={t("rerun.dialog.confirm")}
      canConfirm={facts !== null && unavailable === undefined}
      onConfirm={() => void start()}
    >
      <p className="rerun-video">{videoName}</p>
      {project && choice && (
        <div className="rerun-choice">
          <label className="add-lang">
            {t("import.source")}
            <select className="lang-select" data-testid="rerun-source" value={choice.lang} disabled={busy} onChange={(e) => pickLang(e.target.value)}>
              <SourceOptions unavailable={languages.unavailable} />
              {!SOURCE_LANGS.some((l) => l.code === project.source.lang) && <option value={project.source.lang}>{project.source.lang}</option>}
            </select>
          </label>
          {choice.lang === CHINESE && <KeepScript checked={choice.keepScript} busy={busy} onChange={(keepScript) => setChoice({ lang: choice.lang, keepScript })} />}
        </div>
      )}
      {unavailable !== undefined && (
        <p className="note warn" role="alert">
          {unavailable}
        </p>
      )}
      {!facts && !refusal && <p data-testid="rerun-loading">{t("rerun.dialog.loading")}</p>}
      {changed && (
        <p className="note warn" role="alert" data-testid="rerun-changed">
          {t("rerun.dialog.changed")}
        </p>
      )}
      {facts && project && choice && (
        <div className="rerun-facts" data-testid="rerun-facts">
          <p data-testid="rerun-what">{t("rerun.dialog.what", { langs: targetNames(languages, choice.lang, facts.plan.targets, locale, t) })}</p>
          <p>{t("rerun.dialog.differ")}</p>
          <p>{t("rerun.dialog.edits")}</p>
          <p>{t("rerun.dialog.keep")}</p>
          {choice.lang !== project.source.lang && (
            <p className="note warn" data-testid="rerun-source-change">
              {t("rerun.dialog.sourceChange", { from: sourceLabel(project.source.lang, t), to: sourceLabel(choice.lang, t) })}
            </p>
          )}
          {facts.plan.dropped.length > 0 && (
            <p className="note warn" data-testid="rerun-dropped">
              {t("rerun.dialog.dropped", { source: sourceLabel(choice.lang, t), langs: targetNames(languages, project.source.lang, facts.plan.dropped, locale, t) })}
            </p>
          )}
          {facts.plan.added.length > 0 && (
            <p className="note warn" data-testid="rerun-added">
              {t("rerun.dialog.added", { source: sourceLabel(choice.lang, t), langs: targetNames(languages, choice.lang, facts.plan.added, locale, t) })}
            </p>
          )}
          {project.previous && (
            <p className="note warn" data-testid="rerun-has-backup">
              <span>
                {t("rerun.dialog.backup", { date: dateTime(project.previous.madeAtMs, locale) })}
                {onlyInBackup.length > 0 && (
                  <span className="rerun-backup-only" data-testid="rerun-backup-only">
                    {t("rerun.dialog.backupOnly", { langs: targetNames(languages, project.previous.source.lang, onlyInBackup, locale, t) })}
                  </span>
                )}
              </span>
            </p>
          )}
          {pending && (
            <p className="note" data-testid="rerun-pending">
              {!same(pending.source, choice)
                ? t("rerun.dialog.restart")
                : pending.state === "ready"
                  ? t("rerun.dialog.ready")
                  : t(pending.step === null ? "rerun.dialog.takeUp" : "rerun.dialog.resume")}
            </p>
          )}
          {address !== null && (
            <p className="note cloud" data-testid="rerun-cloud">
              {t("rerun.dialog.cloud", { address })}
            </p>
          )}
        </div>
      )}
      {refusal && (
        <p className="note bad" role="alert" data-testid="rerun-refusal">
          {word(refusal, locale)}
        </p>
      )}
    </Dialog>
  );
}
