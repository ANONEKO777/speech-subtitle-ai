import { useEffect, useState } from "react";
import { type Backend, type LanguageSet, type ProjectView, fetchProject } from "../api/client";
import { type RerunPlan, fetchRerunPlan, startRerun } from "../api/rerun";
import { CHINESE, type ProjectSource, SOURCE_LANGS, offered, sourceLabel } from "../api/sourceLang";
import { useT } from "../i18n/I18nProvider";
import { type Said, said, word } from "../i18n/notice";
import { KeepScript } from "../import/KeepScript";
import { SourceOptions } from "../import/ImportPanel";
import { fetchSettings } from "../manage/api";
import type { LlmSaved } from "../manage/types";
import { leavesThisComputer } from "../settings/llm";
import { Dialog } from "./Dialog";
import { dateTime, targetNames } from "./words";

interface Props {
  readonly backend: Backend;
  readonly projectId: string;
  readonly videoName: string;
  readonly languages: LanguageSet;
  readonly onClose: () => void;
  readonly onStarted: (jobId: string) => void;
}

/** Where the subtitles go when the saved translation model is not on this computer, else null. */
function sentTo(llm: LlmSaved): string | null {
  if (llm.source === "cloud") return llm.cloudUrl;
  return llm.source === "ollama" && leavesThisComputer(llm.ollamaUrl) ? llm.ollamaUrl : null;
}

const same = (a: ProjectSource, b: ProjectSource) => a.lang === b.lang && a.keepScript === b.keepScript;

/** Says what running recognition again will make and replace, and starts it only on the person's word. */
export function RerunDialog({ backend, projectId, videoName, languages, onClose, onStarted }: Props) {
  const { t, locale } = useT();
  const [facts, setFacts] = useState<{ project: ProjectView; llm: LlmSaved } | null>(null);
  const [choice, setChoice] = useState<ProjectSource | null>(null);
  const [planned, setPlanned] = useState<{ choice: ProjectSource; plan: RerunPlan } | null>(null);
  const [refusal, setRefusal] = useState<Said | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    Promise.all([fetchProject(backend, projectId), fetchSettings(backend)]).then(
      ([project, settings]) => {
        if (!alive) return;
        setFacts({ project, llm: settings.llm });
        setChoice(project.pendingRerun?.source ?? project.source);
      },
      (e: unknown) => alive && setRefusal(said(e)),
    );
    return () => {
      alive = false;
    };
  }, [backend, projectId]);

  useEffect(() => {
    if (!choice) return;
    let alive = true;
    setRefusal(null);
    fetchRerunPlan(backend, projectId, choice, t).then(
      (plan) => alive && setPlanned({ choice, plan }),
      (e: unknown) => alive && setRefusal(said(e)),
    );
    return () => {
      alive = false;
    };
  }, [backend, projectId, choice, t]);

  const plan = planned && choice && same(planned.choice, choice) ? planned.plan : null;
  const project = facts?.project;
  const unavailable = choice ? languages.unavailable[offered(choice.lang) ?? "en"] : undefined;
  const address = facts ? sentTo(facts.llm) : null;
  const pending = project?.pendingRerun ?? null;

  /* going back to a language restores its saved setting, so an unfinished run can still be taken up */
  const pickLang = (lang: string) => {
    const saved = [pending?.source, project?.source].find((s) => s?.lang === lang);
    setChoice({ lang, keepScript: saved?.keepScript ?? false });
  };
  /** Languages whose only subtitles are in the backup that a successful run deletes. */
  const onlyInBackup = project?.previous?.langs.filter((code) => !project.translatedLangs.includes(code)) ?? [];

  const start = async () => {
    if (!choice) return;
    setBusy(true);
    setRefusal(null);
    try {
      onStarted(await startRerun(backend, projectId, choice, t));
    } catch (e) {
      setRefusal(said(e));
      setBusy(false);
    }
  };

  return (
    <Dialog
      title={t("rerun.dialog.title")}
      testid="rerun-dialog"
      busy={busy}
      onClose={onClose}
      confirm={t("rerun.dialog.confirm")}
      canConfirm={plan !== null && facts !== null && unavailable === undefined}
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
      {!plan && !refusal && <p data-testid="rerun-loading">{t("rerun.dialog.loading")}</p>}
      {plan && project && choice && (
        <div className="rerun-facts" data-testid="rerun-facts">
          <p data-testid="rerun-what">{t("rerun.dialog.what", { langs: targetNames(languages, choice.lang, plan.targets, locale, t) })}</p>
          <p>{t("rerun.dialog.differ")}</p>
          <p>{t("rerun.dialog.edits")}</p>
          <p>{t("rerun.dialog.keep")}</p>
          {choice.lang !== project.source.lang && (
            <p className="note warn" data-testid="rerun-source-change">
              {t("rerun.dialog.sourceChange", { from: sourceLabel(project.source.lang, t), to: sourceLabel(choice.lang, t) })}
            </p>
          )}
          {plan.dropped.length > 0 && (
            <p className="note warn" data-testid="rerun-dropped">
              {t("rerun.dialog.dropped", { source: sourceLabel(choice.lang, t), langs: targetNames(languages, project.source.lang, plan.dropped, locale, t) })}
            </p>
          )}
          {plan.added.length > 0 && (
            <p className="note warn" data-testid="rerun-added">
              {t("rerun.dialog.added", { source: sourceLabel(choice.lang, t), langs: targetNames(languages, choice.lang, plan.added, locale, t) })}
            </p>
          )}
          {project.previous && (
            <p className="note warn" data-testid="rerun-has-backup">
              {t("rerun.dialog.backup", { date: dateTime(project.previous.madeAtMs, locale) })}
              {onlyInBackup.length > 0 && (
                <span data-testid="rerun-backup-only">{t("rerun.dialog.backupOnly", { langs: targetNames(languages, project.previous.source.lang, onlyInBackup, locale, t) })}</span>
              )}
            </p>
          )}
          {pending && (
            <p className="note" data-testid="rerun-pending">
              {!same(pending.source, choice) ? t("rerun.dialog.restart") : pending.state === "ready" ? t("rerun.dialog.ready") : t("rerun.dialog.resume")}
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
