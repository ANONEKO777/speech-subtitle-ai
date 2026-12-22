import { RefreshCw, TriangleAlert, Undo2 } from "lucide-react";
import { type ReactNode, useState } from "react";
import type { LanguageInfo } from "../api/client";
import type { Target } from "../api/targets";
import type { CueEditing } from "../editor/useCueEditing";
import { ExportMenu, type ExportAction } from "../export/ExportMenu";
import type { ExportItem } from "../export/exports";
import { useT } from "../i18n/I18nProvider";
import { SummaryView } from "../summary/SummaryView";
import { type Retranslation, asked, progressText } from "../editor/retranslate";
import type { Backend } from "../api/client";
import { AddTarget } from "./AddTarget";
import { CueList } from "./CueList";
import type { Cue, SubtitleMode } from "./cues";
import { type FailedKind, failureSummary } from "./failures";
import { languageName } from "../i18n/languageName";
import { RedoOpenButton, type RedoEntry } from "../redorange/entries";

export type Tab = "cues" | "summary" | "library" | "queue";

interface Props {
  readonly backend: Backend;
  readonly projectId: string;
  /** What running recognition again has to say, above the list. */
  readonly notices?: ReactNode;
  /** The button beside the one that adds a subtitle language. */
  readonly langTools?: ReactNode;
  /** The correction with term lists and its review, below the notices. It gets the cues on screen and a way to go to one. */
  readonly terms?: (on: { readonly cues: readonly Cue[]; readonly seek: (cue: Cue) => void }) => ReactNode;
  readonly tab: Tab;
  readonly onTab: (tab: Tab) => void;
  readonly editing: CueEditing;
  readonly active: number;
  readonly mode: SubtitleMode;
  readonly marks: boolean;
  /** The video language of the project. */
  readonly spokenIn?: string;
  readonly languages: readonly LanguageInfo[];
  readonly lang: string;
  readonly onLang: (code: string) => void;
  /** The languages of `languages` that the backend has not judged. */
  readonly experimental: ReadonlySet<string>;
  /** The languages the video can still be translated into, and what picking one does. */
  readonly addable: readonly Target[];
  readonly onAddTarget: (code: string) => void;
  /** Why a language cannot be added now (a job is running on the project), or null. */
  readonly addBlocked: string | null;
  /** The cues of `lang` the translator could not do. */
  readonly failed: ReadonlyMap<number, FailedKind>;
  readonly retranslate: Retranslate;
  readonly summary: string | null | undefined;
  readonly summaryDegraded: boolean;
  readonly summaryFailed?: boolean;
  readonly onMakeSummary: () => void;
  /** Why the summary cannot be made now, or null. */
  readonly summaryBlocked: string | null;
  readonly exports: readonly ExportItem[];
  readonly actions: readonly ExportAction[];
  readonly library: ReactNode;
  readonly batch: ReactNode;
  readonly batchBadge: string | null;
  readonly status: string | null;
  readonly onStatus: (message: string) => void;
  readonly onSeekCue: (cue: Cue) => void;
  readonly onSeekSeconds: (seconds: number) => void;
  /** Recognizing a part again: a row at each long stretch without subtitles and a button under the list. Absent where it cannot be done. */
  readonly redo?: RedoEntry;
}


/** Asking the model to translate lines again: the request under way, why none can start now (null when one can), and the two actions. */
export interface Retranslate {
  readonly run: Retranslation;
  readonly blocked: string | null;
  readonly onLines: (ids: readonly number[]) => void;
  readonly onCancel: () => void;
}

function RetranslateProgress({ run, onCancel }: Pick<Retranslate, "run" | "onCancel">) {
  const { t } = useT();
  if (run.kind === "idle") return null;
  const total = run.ids.length;
  const done = run.kind === "running" ? run.done : run.kind === "settling" ? total : 0;
  const percent = Math.round((done / total) * 100);
  const cancelling = run.kind !== "starting" && run.kind !== "settling" && run.cancelling;
  return (
    <div className="retranslate-note" role="status" data-testid="retranslate-status" data-state={run.kind} data-done={done} data-total={total}>
      <RefreshCw className={run.kind === "settling" && run.failed ? "icon" : "icon spin"} aria-hidden />
      <div className="retranslate-body">
        <span data-testid="retranslate-text">{progressText(run, t)}</span>
        <div className="bar" role="progressbar" aria-label={t("retranslate.title")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
          <div className="bar-fill" style={{ width: `${percent}%` }} />
        </div>
      </div>
      <button type="button" className="ghost" data-testid="retranslate-cancel" disabled={run.kind === "starting" || run.kind === "settling" || cancelling} onClick={onCancel}>
        {t("retranslate.cancel")}
      </button>
    </div>
  );
}

export function SidePanel(p: Props) {
  const { t, plural, locale } = useT();
  const { editing } = p;
  const [onlyFailed, setOnlyFailed] = useState(false);
  const shown = p.languages.find((l) => l.code === p.lang);
  const target = shown ? languageName(locale, shown) : p.lang;
  const optionText = (l: LanguageInfo) => (p.experimental.has(l.code) ? t("import.targetExperimental", { name: languageName(locale, l) }) : languageName(locale, l));
  const { cues, edited, undo } = editing.state;
  const note = editing.failure ?? p.status;
  const again = p.retranslate;
  const cannot = again.blocked ?? (again.run.kind === "idle" ? null : t("retranslate.busy"));
  return (
    <aside className="side" data-testid="side-panel">
      <div className="side-head">
        <div className="tabs" role="tablist">
          {(["cues", "summary", "library", "queue"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              role="tab"
              data-testid={`tab-${tab}`}
              aria-selected={p.tab === tab}
              onClick={() => p.onTab(tab)}
            >
              {t(`player.tab.${tab}`)}
              {tab === "queue" && p.batchBadge && (
                <span className="tab-badge" data-testid="queue-badge">
                  {p.batchBadge}
                </span>
              )}
            </button>
          ))}
        </div>
        <div className="side-tools">
          <button
            type="button"
            className="ghost icon-button"
            data-testid="undo"
            title={t("player.undoTitle")}
            aria-label={t("player.undo")}
            disabled={undo.length === 0}
            onClick={() => void editing.undo()}
          >
            <Undo2 className="icon" aria-hidden />
          </button>
          <ExportMenu backend={p.backend} projectId={p.projectId} items={p.exports} actions={p.actions} onResult={p.onStatus} />
        </div>
      </div>
      {(p.languages.length > 1 || p.addable.length > 0 || p.langTools) && (
        <div className="side-langs" data-testid="side-langs">
          <span className="side-langs-label">{t("player.langs")}</span>
          {p.languages.length > 1 && (
            <select
              className="lang-select"
              data-testid="lang-select"
              aria-label={t("player.langShown")}
              title={shown && optionText(shown)}
              value={p.lang}
              onChange={(e) => p.onLang(e.target.value)}
            >
              {p.languages.map((l) => (
                <option key={l.code} value={l.code}>
                  {optionText(l)}
                </option>
              ))}
            </select>
          )}
          <AddTarget targets={p.addable} blocked={p.addBlocked} onAdd={p.onAddTarget} />
          {p.langTools}
        </div>
      )}
      {p.notices}
      {p.terms?.({ cues, seek: p.onSeekCue })}
      {p.tab === "cues" && <RetranslateProgress run={again.run} onCancel={again.onCancel} />}
      {p.tab === "cues" && p.failed.size > 0 && (
        <div className="failed-note" role="status" data-testid="failed-note" data-count={p.failed.size}>
          <TriangleAlert className="icon" aria-hidden />
          <span data-testid="failed-summary">{failureSummary(p.failed, target, { t, plural }, p.spokenIn)}</span>
          <span className="failed-actions">
            <button
              type="button"
              className="ghost"
              data-testid="retranslate-failed"
              disabled={cannot !== null}
              title={cannot ?? t("retranslate.failedAllTitle")}
              onClick={() => again.onLines(cues.filter((c) => p.failed.has(c.id)).map((c) => c.id))}
            >
              {t("retranslate.failedAll")}
            </button>
            <button type="button" className="ghost" data-testid="failed-filter" aria-pressed={onlyFailed} onClick={() => setOnlyFailed((v) => !v)}>
              {onlyFailed ? t("player.failedShowAll") : t("player.failedOnly")}
            </button>
          </span>
        </div>
      )}
      {p.tab === "cues" ? (
        <CueList
          cues={cues}
          active={p.active}
          mode={p.mode}
          marks={p.marks}
          edited={edited}
          failed={p.failed}
          onlyFailed={onlyFailed && p.failed.size > 0}
          target={target}
          targetLang={p.lang}
          editingId={editing.editingId}
          asked={asked(again.run)}
          retranslateBlocked={cannot}
          onRetranslate={(id) => again.onLines([id])}
          editor={(cue) => ({
            validate: (draft) => editing.validate(cue.id, draft),
            refusal: editing.refusal,
            onCommit: (draft) => editing.commit(cue.id, draft),
            onCancel: editing.cancel,
            retranslateBlocked: cannot,
            onRetranslate: () => {
              editing.cancel();
              again.onLines([cue.id]);
            },
          })}
          onSeek={p.onSeekCue}
          onEdit={editing.begin}
          redo={p.redo ?? null}
        />
      ) : (
        <div className="side-body">
          {p.tab === "library" ? (
            p.library
          ) : p.tab === "queue" ? (
            p.batch
          ) : p.summary === undefined ? null : (
            <>
              {p.summaryDegraded && (
                <p className="summary-notice" role="status" data-testid="summary-degraded">
                  {t("player.summaryDegraded")}
                </p>
              )}
              <SummaryView markdown={p.summary} failed={p.summaryFailed ?? false} lang={p.lang} onSeek={p.onSeekSeconds} onMake={p.onMakeSummary} blocked={p.summaryBlocked} />
            </>
          )}
        </div>
      )}
      <div className="side-foot" data-has-note={note !== null}>
        <span role="status" data-testid="side-status">
          {note ?? (edited.size > 0 ? plural("player.foot.edited", edited.size) : t("player.foot.hint"))}
        </span>
        {p.tab === "cues" && p.redo && <RedoOpenButton redo={p.redo} />}
      </div>
    </aside>
  );
}
