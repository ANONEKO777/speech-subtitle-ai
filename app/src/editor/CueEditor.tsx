import { RefreshCw } from "lucide-react";
import { type KeyboardEvent, useContext, useEffect, useRef, useState } from "react";
import { useT } from "../i18n/I18nProvider";
import type { Cue } from "../player/cues";
import { LangMark } from "../player/LangMark";
import { SpokenLang } from "../player/spokenLang";
import { type Draft, formatClock, normalizeText, parseClock } from "./validate";

export interface EditorHooks {
  /** The reason the draft cannot be saved, or null. */
  readonly validate: (draft: Draft) => string | null;
  /** The backend's reason for refusing the last save, shown until the next attempt. */
  readonly refusal: string | null;
  readonly onCommit: (draft: Draft) => Promise<boolean>;
  readonly onCancel: () => void;
  /** Asks the model to translate the cue again, once the draft is saved as an edit (which Ctrl+Z puts back) or was never changed. */
  readonly onRetranslate: () => void;
  /** Why the model cannot be asked now, or null. */
  readonly retranslateBlocked: string | null;
}

/** Inline editor for one cue: the target language text and the two times. The source line is shown for reference and cannot be changed. */
export function CueEditor({ cue, hooks, marks, targetLang }: { readonly cue: Cue; readonly hooks: EditorHooks; readonly marks: boolean; readonly targetLang: string }) {
  const { t } = useT();
  const spoken = useContext(SpokenLang);
  const [zh, setZh] = useState(cue.zh);
  const [start, setStart] = useState(formatClock(cue.startMs));
  const [end, setEnd] = useState(formatClock(cue.endMs));
  const root = useRef<HTMLDivElement>(null);
  const over = useRef(false);
  const [typedOnSource, setTypedOnSource] = useState(false);
  const errorLine = useRef<HTMLParagraphElement>(null);

  const startMs = parseClock(start);
  const endMs = parseClock(end);
  const draft = startMs === null || endMs === null ? null : { zh: normalizeText(zh), startMs, endMs };
  const problem =
    draft === null ? t("editor.badTime") : (hooks.validate(draft) ?? hooks.refusal ?? (typedOnSource ? t("editor.problem.sourceLocked") : null));

  useEffect(() => {
    const line = errorLine.current;
    const list = line?.closest("ol");
    if (!line || !list) return;
    const hidden = line.getBoundingClientRect().bottom - list.getBoundingClientRect().bottom;
    if (hidden > 0) list.scrollTop += hidden;
  }, [problem]);

  const commit = async () => {
    if (over.current || draft === null) return;
    over.current = true;
    over.current = await hooks.onCommit(draft);
  };

  const cancel = () => {
    over.current = true;
    hooks.onCancel();
  };

  const retranslate = async () => {
    if (over.current || draft === null) return;
    over.current = true;
    over.current = await hooks.onCommit(draft);
    if (over.current) hooks.onRetranslate();
  };

  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      cancel();
    } else if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void commit();
    }
  };

  return (
    <div
      className="editor"
      ref={root}
      data-testid="cue-editor"
      data-invalid={problem !== null}
      onKeyDown={onKey}
      onBlur={(e) => {
        if (!root.current?.contains(e.relatedTarget as Node | null)) void commit();
      }}
    >
      <div className="editor-times">
        <label>
          <span>{t("editor.start")}</span>
          <input
            data-testid="edit-start"
            value={start}
            inputMode="decimal"
            spellCheck={false}
            aria-invalid={startMs === null}
            onChange={(e) => setStart(e.target.value)}
          />
        </label>
        <label>
          <span>{t("editor.end")}</span>
          <input
            data-testid="edit-end"
            value={end}
            inputMode="decimal"
            spellCheck={false}
            aria-invalid={endMs === null}
            onChange={(e) => setEnd(e.target.value)}
          />
        </label>
      </div>
      <textarea
        data-testid="edit-text"
        lang={targetLang}
        aria-label={t("editor.textAria")}
        value={zh}
        rows={Math.max(2, zh.split("\n").length)}
        autoFocus
        onFocus={(e) => e.currentTarget.setSelectionRange(zh.length, zh.length)}
        onChange={(e) => setZh(e.target.value)}
      />
      <p
        className="editor-src"
        data-testid="edit-source"
        lang={spoken(cue.lang)}
        data-cue-lang={cue.lang}
        tabIndex={0}
        title={t("editor.sourceTitle")}
        onKeyDown={(e) => {
          if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
            e.stopPropagation();
            setTypedOnSource(true);
          }
        }}
        onPaste={() => setTypedOnSource(true)}
      >
        {marks && <LangMark lang={cue.lang} />}
        {cue.src}
      </p>
      {problem && (
        <p className="editor-error" role="alert" data-testid="edit-error" ref={errorLine}>
          {problem}
        </p>
      )}
      <div className="editor-foot">
        <p className="editor-hint">{t("editor.hint")}</p>
        <button
          type="button"
          className="ghost editor-retranslate"
          data-testid="retranslate-line"
          disabled={hooks.retranslateBlocked !== null}
          title={hooks.retranslateBlocked ?? t("retranslate.lineTitle")}
          onClick={() => void retranslate()}
        >
          <RefreshCw className="icon" aria-hidden />
          {t("retranslate.line")}
        </button>
      </div>
    </div>
  );
}
