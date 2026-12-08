import type { Detected } from "../api/detect";
import { CHINESE, type SourceLang, type Unavailable, sourceNote } from "../api/sourceLang";
import { useT } from "../i18n/I18nProvider";
import { DetectNote, hasDetectNote } from "./DetectNote";
import { SourcePick } from "./ImportPanel";
import { KeepScript } from "./KeepScript";

interface Props {
  /** In the player the video language picker moves into this bar, because the toolbar has no spare width there. The bar is then always there, so the language of a new import is always in sight. */
  readonly playing: boolean;
  readonly busy: boolean;
  readonly sourceLang: SourceLang | null;
  readonly unavailable: Unavailable;
  readonly onSourceLang: (code: SourceLang | null) => void;
  readonly keepScript: boolean;
  readonly onKeepScript: (keep: boolean) => void;
  readonly found: Detected | undefined;
  /** The subtitle language picked on the home screen has not been judged by the backend. */
  readonly experimentalPick: boolean;
}

/** The line under the toolbar: what to know about the video language and the subtitle language picked. Outside the player it is not there when it has nothing to say. */
export function SourceBar({ playing, busy, sourceLang, unavailable, onSourceLang, keepScript, onKeepScript, found, experimentalPick }: Props) {
  const { t } = useT();
  const note = sourceLang === null ? undefined : sourceNote(sourceLang, t);
  if (!playing && !note && !hasDetectNote(found) && !experimentalPick) return null;
  return (
    <div className="source-bar" data-testid="source-bar">
      {playing && <SourcePick busy={busy} sourceLang={sourceLang} unavailable={unavailable} onSourceLang={onSourceLang} label={t("import.sourceNext")} />}
      {note && (
        <p className="source-note" data-testid="source-note">
          {note}
        </p>
      )}
      {sourceLang === CHINESE && <KeepScript checked={keepScript} busy={busy} onChange={onKeepScript} />}
      {experimentalPick && (
        <p className="source-note" data-testid="target-hint">
          {t("targets.experimentalHint")}
        </p>
      )}
      <DetectNote found={found} picked={sourceLang} unavailable={unavailable} onSwitch={onSourceLang} />
    </div>
  );
}
