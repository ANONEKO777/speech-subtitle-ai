import { useCallback } from "react";
import { ApiError, type Backend, type LanguageSet, fetchProject } from "../api/client";
import { type Backup, putBack } from "../api/rerun";
import { type ProjectSource, sourceLabel } from "../api/sourceLang";
import { useT } from "../i18n/I18nProvider";
import { word } from "../i18n/notice";
import { Dialog } from "./Dialog";
import { useQuestion } from "./useQuestion";
import { dateTime, targetNames } from "./words";

interface Props {
  readonly backend: Backend;
  readonly projectId: string;
  readonly videoName: string;
  readonly languages: LanguageSet;
  readonly onClose: () => void;
  /** The backup is in place. */
  readonly onDone: () => Promise<void>;
  /** The put back failed, so the screen behind may be out of date. */
  readonly onRefused: () => Promise<void>;
}

interface Facts {
  readonly backup: Backup;
  /** The subtitles the project has now. */
  readonly source: ProjectSource;
  readonly langs: readonly string[];
}

const told = ({ backup, source, langs }: Facts) => [backup, source, [...langs].sort()];

export function PutBackDialog({ backend, projectId, videoName, languages, onClose, onDone, onRefused }: Props) {
  const { t, locale } = useT();
  const read = useCallback(async (): Promise<Facts> => {
    const project = await fetchProject(backend, projectId);
    if (project.activeJob !== null) throw new ApiError(409, t("errors.jobRunning"));
    if (!project.previous) throw new ApiError(404, t("notice.rerun.noBackup"));
    return { backup: project.previous, source: project.source, langs: project.translatedLangs };
  }, [backend, projectId, t]);
  const { facts, refusal, changed, busy, confirm } = useQuestion(read, told);
  const lost = facts ? facts.langs.filter((code) => !facts.backup.langs.includes(code)) : [];

  const run = () =>
    confirm(async ({ backup }) => {
      await putBack(backend, projectId, backup.madeAtMs, t);
      await onDone();
    }, onRefused);

  return (
    <Dialog
      title={t("rerun.putBack.title")}
      testid="put-back-dialog"
      busy={busy}
      onClose={onClose}
      confirm={t("rerun.putBack.confirm")}
      canConfirm={facts !== null && refusal === null}
      onConfirm={() => void run()}
    >
      <p className="rerun-video">{videoName}</p>
      {changed && (
        <p className="note warn" role="alert" data-testid="put-back-changed">
          {t("rerun.dialog.changed")}
        </p>
      )}
      {facts && (
        <>
          <p>{t("rerun.putBack.what", { date: dateTime(facts.backup.madeAtMs, locale) })}</p>
          <p data-testid="put-back-langs">{t("rerun.putBack.langs", { langs: targetNames(languages, facts.backup.source.lang, facts.backup.langs, locale, t) })}</p>
          {lost.length > 0 && (
            <p className="note warn" data-testid="put-back-lost">
              {t("rerun.putBack.lost", { langs: targetNames(languages, facts.source.lang, lost, locale, t) })}
            </p>
          )}
          {facts.backup.source.lang !== facts.source.lang && (
            <p className="note warn" data-testid="put-back-source">
              {t("rerun.putBack.source", { source: sourceLabel(facts.backup.source.lang, t) })}
            </p>
          )}
          <p>{t("rerun.putBack.swap")}</p>
        </>
      )}
      {refusal && (
        <p className="note bad" role="alert" data-testid="put-back-refusal">
          {word(refusal, locale)}
        </p>
      )}
    </Dialog>
  );
}
