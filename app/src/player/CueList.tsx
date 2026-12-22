import { Pencil, RefreshCw, TriangleAlert } from "lucide-react";
import { type KeyboardEvent, type ReactNode, memo, useContext, useEffect, useMemo, useRef } from "react";
import { useT } from "../i18n/I18nProvider";
import { CueEditor, type EditorHooks } from "../editor/CueEditor";
import { HoleRow, type RedoEntry } from "../redorange/entries";
import { findHoles } from "../redorange/holes";
import { type Cue, type SubtitleMode } from "./cues";
import { type FailedKind, failureTitle, translationLang } from "./failures";
import { LangMark } from "./LangMark";
import { SpokenLang } from "./spokenLang";

export function clock(ms: number): string {
  const s = Math.floor(ms / 1000);
  const h = Math.floor(s / 3600);
  const m = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return h > 0 ? `${h}:${m}:${ss}` : `${m}:${ss}`;
}

interface RowProps {
  readonly cue: Cue;
  readonly n: number;
  readonly active: boolean;
  readonly mode: SubtitleMode;
  readonly edited: boolean;
  readonly marks: boolean;
  /** The translation of this cue failed, and what the cue shows instead. */
  readonly failed: FailedKind | undefined;
  /** The name of the language the cues are translated into, and its code. */
  readonly target: string;
  readonly targetLang: string;
  readonly editor: EditorHooks | null;
  /** The model is translating this cue again. */
  readonly asked: boolean;
  /** Why no cue can be translated again now, or null. */
  readonly retranslateBlocked: string | null;
  readonly onSeek: (cue: Cue) => void;
  readonly onEdit: (id: number) => void;
  readonly onRetranslate: (id: number) => void;
}

/** Memoized so a cue change re-renders the two rows whose `active` flipped, not the whole list. */
const Row = memo(function Row({ cue, n, active, mode, edited, marks, failed, target, targetLang, editor, asked, retranslateBlocked, onSeek, onEdit, onRetranslate }: RowProps) {
  const { t } = useT();
  const spoken = useContext(SpokenLang);
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "F2") {
      e.preventDefault();
      onEdit(cue.id);
    }
  };
  const button = useRef<HTMLButtonElement>(null);
  const wasEditing = useRef(false);
  useEffect(() => {
    if (wasEditing.current && !editor && document.activeElement === document.body) button.current?.focus();
    wasEditing.current = editor !== null;
  }, [editor]);
  return (
    <li
      data-testid={`cue-${n}`}
      data-active={active}
      data-edited={edited}
      data-failed={failed}
      data-editing={editor !== null}
      data-retranslating={asked || undefined}
      data-start={cue.startMs}
    >
      {editor ? (
        <CueEditor cue={cue} hooks={editor} marks={marks} targetLang={targetLang} />
      ) : (
        <button
          ref={button}
          type="button"
          title={t("player.cue.edit")}
          onClick={() => onSeek(cue)}
          onDoubleClick={() => onEdit(cue.id)}
          onKeyDown={onKey}
        >
          <span className="time">
            {clock(cue.startMs)}
            {edited && <Pencil className="edited-mark" aria-label={t("player.cue.edited")} data-testid="edited-mark" />}
            {failed && (
              <span className="failed-mark" role="img" aria-label={t("player.cue.failed")} title={failureTitle(failed, target, t)} data-testid="failed-mark" data-kind={failed}>
                <TriangleAlert className="icon" aria-hidden />
              </span>
            )}
          </span>
          <span className="text">
            {mode !== "zh" && (
              <span className="src" lang={spoken(cue.lang)} data-cue-lang={cue.lang}>
                {marks && <LangMark lang={cue.lang} />}
                {cue.src}
              </span>
            )}
            {mode !== "en" && (failed === "empty" ? <span className="zh missing">{t("player.cue.none")}</span> : <span className="zh" lang={spoken(translationLang(cue, targetLang, failed))}>{cue.zh}</span>)}
          </span>
        </button>
      )}
      {!editor && failed && (
        <button
          type="button"
          className="ghost icon-button row-retranslate"
          data-testid="retranslate-row"
          aria-label={t("retranslate.row")}
          title={retranslateBlocked ?? t("retranslate.row")}
          disabled={retranslateBlocked !== null}
          onClick={() => onRetranslate(cue.id)}
        >
          <RefreshCw className="icon" aria-hidden />
        </button>
      )}
    </li>
  );
});

interface Props {
  readonly cues: readonly Cue[];
  readonly active: number;
  readonly mode: SubtitleMode;
  /** Whether each cue shows its language, as in a mixed talk. */
  readonly marks: boolean;
  readonly edited: ReadonlySet<number>;
  /** The cues the translator could not do, by id. */
  readonly failed: ReadonlyMap<number, FailedKind>;
  /** Show only the cues in `failed`. */
  readonly onlyFailed: boolean;
  readonly target: string;
  readonly targetLang: string;
  readonly editingId: number | null;
  /** Hooks for the editor of the cue being edited. */
  readonly editor: (cue: Cue) => EditorHooks;
  /** The cues the model is translating again. */
  readonly asked: ReadonlySet<number>;
  readonly retranslateBlocked: string | null;
  readonly onSeek: (cue: Cue) => void;
  readonly onEdit: (id: number) => void;
  readonly onRetranslate: (id: number) => void;
  /** Recognizing a part again, which puts a row at each long stretch without subtitles. Null where it cannot be done. */
  readonly redo: RedoEntry | null;
}

export function CueList({ cues, active, mode, marks, edited, failed, onlyFailed, target, targetLang, editingId, editor, asked, retranslateBlocked, onSeek, onEdit, onRetranslate, redo }: Props) {
  const list = useRef<HTMLOListElement>(null);
  const showHoles = redo !== null && !onlyFailed;
  const durationMs = redo?.durationMs ?? 0;
  const holes = useMemo(() => (showHoles ? findHoles(cues, durationMs) : []), [showHoles, cues, durationMs]);

  useEffect(() => {
    const box = list.current;
    const item = box?.querySelector('[data-active="true"]');
    if (!box || !(item instanceof HTMLElement)) return;
    const edge = box.getBoundingClientRect();
    const row = item.getBoundingClientRect();
    if (row.top < edge.top) box.scrollTop += row.top - edge.top;
    else if (row.bottom > edge.bottom) box.scrollTop += row.bottom - edge.bottom;
  }, [active]);

  const rows: ReactNode[] = [];
  let next = 0;
  const holesUpTo = (ms: number) => {
    for (let hole = holes[next]; redo && hole && hole.endMs <= ms; hole = holes[++next]) rows.push(<HoleRow key={`hole-${hole.startMs}`} hole={hole} redo={redo} />);
  };
  cues.forEach((cue, i) => {
    holesUpTo(cue.startMs);
    if (onlyFailed && !failed.has(cue.id)) return;
    rows.push(
      <Row
        key={cue.id}
        cue={cue}
        n={i + 1}
        active={i === active}
        mode={mode}
        marks={marks}
        edited={edited.has(cue.id)}
        failed={failed.get(cue.id)}
        target={target}
        targetLang={targetLang}
        editor={cue.id === editingId ? editor(cue) : null}
        asked={asked.has(cue.id)}
        retranslateBlocked={retranslateBlocked}
        onSeek={onSeek}
        onEdit={onEdit}
        onRetranslate={onRetranslate}
      />,
    );
  });
  holesUpTo(Infinity);

  return (
    <ol className="cues" ref={list} data-testid="cue-list">
      {rows}
    </ol>
  );
}
