import { Check, CheckCheck, Redo2, Undo2 } from "lucide-react";
import { useMemo } from "react";
import type { FixReport, TermFix } from "../api/termLists";
import { formatClock } from "../editor/validate";
import { useT } from "../i18n/I18nProvider";
import type { Cue } from "../player/cues";
import { highlight } from "./highlight";

interface Props {
  readonly report: FixReport;
  /** The cues on screen, for the time of each fix. */
  readonly cues: readonly Cue[];
  readonly onSeek: (cue: Cue) => void;
  readonly onUndo: (ids: readonly number[]) => void;
  readonly onRedo: (ids: readonly number[]) => void;
  readonly onDone: () => void;
  /** An undo or a redo is on its way. */
  readonly acting: boolean;
}

function Marked({ text, terms }: { readonly text: string; readonly terms: readonly string[] }) {
  return (
    <>
      {highlight(text, terms).map((piece, i) => (piece.hit ? <mark key={i}>{piece.text}</mark> : <span key={i}>{piece.text}</span>))}
    </>
  );
}

/**
 * What a correction with term lists changed or only suggests, one row for each line: the time, the text before and
 * after with the wanted term marked, whether it stands, and an undo, a redo, or an apply for a suggestion. A click on a
 * row goes to the line in the video. "Done" closes the review and leaves the lines as they are, as hand edits.
 */
export function TermFixPanel({ report, cues, onSeek, onUndo, onRedo, onDone, acting }: Props) {
  const { t, plural } = useT();
  const byId = useMemo(() => new Map(cues.map((c) => [c.id, c])), [cues]);
  const applied = report.fixes.filter((f) => f.state === "applied").map((f) => f.id);
  const changed = report.fixes.filter((f) => !f.suggested).length;
  const offered = report.fixes.length - changed;
  const row = (fix: TermFix) => {
    const cue = byId.get(fix.id);
    return (
      <li key={fix.id} className="term-fix-row" data-testid={`term-fix-row-${fix.id}`} data-state={fix.state} data-suggested={fix.suggested}>
        <button
          type="button"
          className="term-fix-text"
          data-testid={`term-fix-seek-${fix.id}`}
          disabled={!cue}
          title={cue ? t("terms.fix.seek") : undefined}
          onClick={() => cue && onSeek(cue)}
        >
          <span className="term-fix-time">{cue ? formatClock(cue.startMs) : ""}</span>
          <span className="term-fix-before">{fix.before}</span>
          <span className="term-fix-after">
            <span className="term-fix-arrow" aria-hidden>
              →{" "}
            </span>
            <Marked text={fix.after} terms={fix.terms} />
          </span>
        </button>
        <span className="term-fix-state" data-testid={`term-fix-state-${fix.id}`}>
          {t(`terms.fix.state.${fix.state}`)}
        </span>
        {fix.state === "applied" && (
          <button type="button" className="ghost" data-testid={`term-fix-undo-${fix.id}`} disabled={acting} onClick={() => onUndo([fix.id])}>
            <Undo2 className="icon" aria-hidden />
            {t("terms.fix.undo")}
          </button>
        )}
        {fix.state === "undone" && (
          <button type="button" className="ghost" data-testid={`term-fix-redo-${fix.id}`} disabled={acting} onClick={() => onRedo([fix.id])}>
            <Redo2 className="icon" aria-hidden />
            {t("terms.fix.redo")}
          </button>
        )}
        {fix.state === "suggested" && (
          <button type="button" className="ghost" data-testid={`term-fix-apply-${fix.id}`} disabled={acting} onClick={() => onRedo([fix.id])}>
            <Check className="icon" aria-hidden />
            {t("terms.fix.apply")}
          </button>
        )}
      </li>
    );
  };
  return (
    <section className="term-fix-panel" data-testid="term-fix-panel" aria-label={t("terms.fix.title")}>
      <div className="term-fix-head">
        <strong>{t("terms.fix.title")}</strong>
        <span className="term-fix-counts" data-testid="term-fix-counts">
          {plural("terms.fix.looked", report.looked)}
          {report.unchecked > 0 && ` ${plural("terms.fix.unchecked", report.unchecked)}`}
        </span>
      </div>
      {report.auto && (
        <p className="term-fix-auto" data-testid="term-fix-auto">
          {t("terms.fix.auto")}
        </p>
      )}
      {report.fixes.length === 0 ? (
        <p className="term-fix-none" data-testid="term-fix-none">
          {t("terms.fix.none")}
        </p>
      ) : (
        <>
          {changed > 0 && <p className="term-fix-summary">{plural("terms.fix.fixed", changed)}</p>}
          {offered > 0 && (
            <p className="term-fix-summary" data-testid="term-fix-offered">
              {plural("terms.fix.offered", offered)}
            </p>
          )}
          <ul className="term-fix-list">{report.fixes.map(row)}</ul>
        </>
      )}
      <div className="term-fix-actions">
        {changed > 0 && (
          <button type="button" data-testid="term-fix-undo-all" disabled={acting || applied.length === 0} onClick={() => onUndo(applied)}>
            <Undo2 className="icon" aria-hidden />
            {t("terms.fix.undoAll")}
          </button>
        )}
        <button type="button" className="primary" data-testid="term-fix-done" onClick={onDone}>
          <CheckCheck className="icon" aria-hidden />
          {t("terms.fix.done")}
        </button>
      </div>
    </section>
  );
}
