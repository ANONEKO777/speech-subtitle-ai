import { Trash2 } from "lucide-react";
import { useCallback } from "react";
import type { Backend, LanguageSet } from "../api/client";
import { type DeletionFacts, deleteProject, fetchDeletion } from "../api/deletion";
import { useT } from "../i18n/I18nProvider";
import { languageName } from "../i18n/languageName";
import { type Said, word } from "../i18n/notice";
import { Dialog } from "../rerun/Dialog";
import { useQuestion } from "../rerun/useQuestion";
import { dateTime } from "../rerun/words";

interface Props {
  readonly backend: Backend;
  readonly projectId: string;
  /** What the library calls the video. */
  readonly title: string;
  readonly languages: LanguageSet;
  readonly onClose: () => void;
  /** Runs when the deletion is certain to be asked for, before it is. */
  readonly onDeleting: () => void;
  /** The video is gone from the library. `unfinished` says why some of its data waits. */
  readonly onDeleted: (unfinished: Said | null) => void;
}

const told = (facts: DeletionFacts) => facts.token;

/** What is lost, one line each. */
function useLost(facts: DeletionFacts, languages: LanguageSet): string[] {
  const { t, plural, locale } = useT();
  const names = (codes: readonly string[]) =>
    codes.map((code) => languageName(locale, languages.languages.find((l) => l.code === code) ?? { code })).join(t("common.listSeparator"));
  const lines: string[] = [];
  if (facts.subtitleLangs.length > 0) lines.push(t("libraryDelete.lost.subtitles", { langs: names(facts.subtitleLangs) }));
  if (facts.transcript) lines.push(t("libraryDelete.lost.transcript"));
  if (facts.editedLines > 0) lines.push(plural("libraryDelete.lost.edits", facts.editedLines));
  if (facts.unreadableEdits) lines.push(t("libraryDelete.lost.editsUnreadable"));
  if (facts.summaryLangs.length > 0) lines.push(t("libraryDelete.lost.summary", { langs: names(facts.summaryLangs) }));
  if (facts.unfinishedLangs.length > 0) lines.push(t("libraryDelete.lost.unfinished", { langs: names(facts.unfinishedLangs) }));
  const { backup } = facts;
  if (backup) {
    lines.push(backup.madeAtMs > 0 ? t("libraryDelete.lost.backup", { date: dateTime(backup.madeAtMs, locale) }) : t("libraryDelete.lost.backupUndated"));
    const only = backup.langs.filter((code) => !facts.subtitleLangs.includes(code));
    if (only.length > 0) lines.push(t("libraryDelete.lost.backupOnly", { langs: names(only) }));
    if (backup.editedLines > 0) lines.push(plural("libraryDelete.lost.backupEdits", backup.editedLines));
    if (backup.unreadableEdits) lines.push(t("libraryDelete.lost.backupEditsUnreadable"));
  }
  if (facts.pendingRerun) lines.push(t("libraryDelete.lost.pending"));
  if (facts.setAside > 0) lines.push(plural("libraryDelete.lost.setAside", facts.setAside));
  if (facts.linkedTo === null) lines.push(t("libraryDelete.lost.playback"));
  if (facts.batchRows > 0) lines.push(plural("libraryDelete.lost.batch", facts.batchRows));
  return lines;
}

function Facts({ facts, languages }: { facts: DeletionFacts; languages: LanguageSet }) {
  const { t } = useT();
  const lost = useLost(facts, languages);
  return (
    <div className="rerun-facts">
      {!facts.readable && (
        <p className="note warn" data-testid="delete-unreadable">
          {t("libraryDelete.unreadable")}
        </p>
      )}
      {lost.length > 0 && (
        <>
          <p>{t("libraryDelete.lostHeading")}</p>
          <ul className="delete-list" data-testid="delete-lost">
            {lost.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </>
      )}
      <p className="delete-stays" data-testid="delete-video">
        {facts.videoPath === null
          ? t("libraryDelete.videoUnknown")
          : t(facts.videoExists ? "libraryDelete.videoStays" : "libraryDelete.videoMissing", { path: facts.videoPath })}
      </p>
      <p>{t("libraryDelete.exportsStay")}</p>
      {facts.linkedTo !== null && (
        <p className="note warn" data-testid="delete-linked">
          {t("libraryDelete.linked", { path: facts.linkedTo })}
        </p>
      )}
      {facts.kept.length > 0 && (
        <div data-testid="delete-kept">
          <p>{t("libraryDelete.kept")}</p>
          <ul className="delete-list delete-paths">
            {facts.kept.map((path) => (
              <li key={path}>{path}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function DeleteDialog({ backend, projectId, title, languages, onClose, onDeleting, onDeleted }: Props) {
  const { t, locale } = useT();
  const read = useCallback(() => fetchDeletion(backend, projectId), [backend, projectId]);
  const { facts, refusal, changed, busy, confirm } = useQuestion(read, told);

  const run = () =>
    confirm(async ({ token }) => {
      onDeleting();
      onDeleted(await deleteProject(backend, projectId, token));
    });

  return (
    <Dialog
      title={t("libraryDelete.title")}
      testid="delete-dialog"
      busy={busy}
      onClose={onClose}
      confirm={t("libraryDelete.confirm")}
      canConfirm={facts !== null && refusal === null}
      onConfirm={() => void run()}
      icon={<Trash2 className="icon warn" aria-hidden />}
    >
      <p className="rerun-video">{title}</p>
      {changed && (
        <p className="note warn" role="alert" data-testid="delete-changed">
          {t("rerun.dialog.changed")}
        </p>
      )}
      {facts && <Facts facts={facts} languages={languages} />}
      {refusal && (
        <p className="note bad" role="alert" data-testid="delete-refusal">
          {word(refusal, locale)}
        </p>
      )}
    </Dialog>
  );
}
