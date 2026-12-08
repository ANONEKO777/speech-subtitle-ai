import { useState } from "react";
import type { Backend, LanguageInfo, LanguageSet } from "../api/client";
import { type Backup, putBack } from "../api/rerun";
import { type ProjectSource, sourceLabel } from "../api/sourceLang";
import { useT } from "../i18n/I18nProvider";
import { type Said, said, word } from "../i18n/notice";
import { Dialog } from "./Dialog";
import { dateTime, targetNames } from "./words";

interface Props {
  readonly backend: Backend;
  readonly projectId: string;
  readonly backup: Backup;
  /** The subtitles on screen now. */
  readonly source: ProjectSource;
  readonly shown: readonly LanguageInfo[];
  readonly languages: LanguageSet;
  readonly onClose: () => void;
  /** The backup is in place. */
  readonly onDone: () => Promise<void>;
  /** The request failed, so the screen behind may be out of date. */
  readonly onRefused: () => Promise<void>;
}

export function PutBackDialog({ backend, projectId, backup, source, shown, languages, onClose, onDone, onRefused }: Props) {
  const { t, locale } = useT();
  const [refusal, setRefusal] = useState<Said | null>(null);
  const [busy, setBusy] = useState(false);
  const lost = shown.map((l) => l.code).filter((code) => !backup.langs.includes(code));

  const run = async () => {
    setBusy(true);
    try {
      await putBack(backend, projectId, backup.madeAtMs);
    } catch (e) {
      setRefusal(said(e));
      await onRefused();
      setBusy(false);
      return;
    }
    await onDone();
  };

  return (
    <Dialog
      title={t("rerun.putBack.title")}
      testid="put-back-dialog"
      busy={busy}
      onClose={onClose}
      confirm={t("rerun.putBack.confirm")}
      canConfirm={refusal === null}
      onConfirm={() => void run()}
    >
      <p>{t("rerun.putBack.what", { date: dateTime(backup.madeAtMs, locale) })}</p>
      <p data-testid="put-back-langs">{t("rerun.putBack.langs", { langs: targetNames(languages, backup.source.lang, backup.langs, locale, t) })}</p>
      {lost.length > 0 && (
        <p className="note warn" data-testid="put-back-lost">
          {t("rerun.putBack.lost", { langs: targetNames(languages, source.lang, lost, locale, t) })}
        </p>
      )}
      {backup.source.lang !== source.lang && (
        <p className="note warn" data-testid="put-back-source">
          {t("rerun.putBack.source", { source: sourceLabel(backup.source.lang, t) })}
        </p>
      )}
      <p>{t("rerun.putBack.swap")}</p>
      {refusal && (
        <p className="note bad" role="alert" data-testid="put-back-refusal">
          {word(refusal, locale)}
        </p>
      )}
    </Dialog>
  );
}
