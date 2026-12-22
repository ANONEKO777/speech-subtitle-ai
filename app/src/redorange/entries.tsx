import { useId } from "react";
import { useT } from "../i18n/I18nProvider";
import type { TimeRange } from "../rangeburn/timeline";
import { holeWords } from "./words";
import "./redorange.css";

/** The ways into recognizing a part again: why it cannot start now (null when it can), the length of the video (0 while unknown), and opening the dialog on a part, or with null where the player is. */
export interface RedoEntry {
  readonly blocked: string | null;
  readonly durationMs: number;
  readonly onOpen: (part: TimeRange | null) => void;
}

/** A row of the subtitle list where a long stretch has no subtitles, with a button that opens the dialog on that stretch. */
export function HoleRow({ hole, redo }: { readonly hole: TimeRange; readonly redo: RedoEntry }) {
  const { t } = useT();
  const text = useId();
  return (
    <li className="cue-hole" data-testid="cue-hole" data-start={hole.startMs} data-end={hole.endMs}>
      <span id={text}>{holeWords(hole, redo.durationMs, t)}</span>
      <button
        type="button"
        className="ghost"
        data-testid="cue-hole-redo"
        aria-describedby={text}
        title={redo.blocked ?? undefined}
        disabled={redo.blocked !== null}
        onClick={() => redo.onOpen(hole)}
      >
        {t("redoRange.start")}
      </button>
    </li>
  );
}

/** The button under the subtitle list that opens the dialog where the player is. */
export function RedoOpenButton({ redo }: { readonly redo: RedoEntry }) {
  const { t } = useT();
  return (
    <button
      type="button"
      className="ghost redo-open"
      data-testid="redo-range-open"
      title={redo.blocked ?? undefined}
      disabled={redo.blocked !== null || !(redo.durationMs > 0)}
      onClick={() => redo.onOpen(null)}
    >
      {t("redoRange.open")}
    </button>
  );
}
