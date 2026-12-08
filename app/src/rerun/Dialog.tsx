import { TriangleAlert } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useEffect, useRef } from "react";
import { useT } from "../i18n/I18nProvider";

interface Props {
  readonly title: string;
  readonly testid: string;
  /** The work is under way, so the dialog cannot be left. */
  readonly busy: boolean;
  readonly onClose: () => void;
  /** Null while there is nothing to confirm yet. */
  readonly confirm: string | null;
  readonly canConfirm: boolean;
  readonly onConfirm: () => void;
  readonly children: ReactNode;
  /** In place of the warning sign, for a question that replaces nothing. */
  readonly icon?: ReactNode;
  /** A second way on, between Cancel and the confirm button. */
  readonly extra?: { readonly label: string; readonly run: () => void };
  /** Set by a dialog that asks different things in turn. */
  readonly phase?: string;
}

const FOCUSABLE = ":is(button, select, input):not(:disabled)";

const isRadio = (el: Element | null): el is HTMLInputElement => el instanceof HTMLInputElement && el.type === "radio";

/** Where Tab stops. A group of radio buttons is one stop: the focused one, else the checked one, else the end it is entered from. */
function tabStops(root: HTMLElement, back: boolean): HTMLElement[] {
  const all = [...root.querySelectorAll<HTMLElement>(FOCUSABLE)];
  return all.filter((el) => {
    if (!isRadio(el)) return true;
    const group = all.filter(isRadio).filter((other) => other.name === el.name);
    return el === (group.find((o) => o === document.activeElement) ?? group.find((o) => o.checked) ?? group.at(back ? -1 : 0));
  });
}

/**
 * A question before something is done. The focus starts on Cancel, stays inside, and goes back
 * where it was. Its keys never reach the player behind it.
 */
export function Dialog({ title, testid, busy, onClose, confirm, canConfirm, onConfirm, children, icon, extra, phase }: Props) {
  const { t } = useT();
  const root = useRef<HTMLDivElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const opener = document.activeElement;
    cancel.current?.focus();
    return () => {
      if (opener instanceof HTMLElement) opener.focus();
    };
  }, []);
  /* a button that becomes disabled or goes away drops the focus to the page, where the player's shortcuts listen */
  useEffect(() => {
    if (busy) root.current?.focus();
  }, [busy]);
  useEffect(() => {
    if (phase !== undefined && !root.current?.contains(document.activeElement)) cancel.current?.focus();
  }, [phase]);
  const onKeyDown = (e: KeyboardEvent) => {
    e.stopPropagation();
    if (e.key === "Escape" && !busy) {
      e.preventDefault();
      onClose();
    }
    if (e.key !== "Tab" || !root.current) return;
    const all = tabStops(root.current, e.shiftKey);
    const next = e.shiftKey ? all.at(-1) : all[0];
    const edge = e.shiftKey ? all[0] : all.at(-1);
    if (document.activeElement === edge || !all.includes(document.activeElement as HTMLElement)) {
      e.preventDefault();
      next?.focus();
    }
  };
  return (
    <div
      className="modal"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      data-testid={testid}
      data-phase={phase}
      ref={root}
      tabIndex={-1}
      onKeyDown={onKeyDown}
      onKeyUp={(e) => e.stopPropagation()}
    >
      <div className="modal-card manage-dialog rerun-dialog">
        <div className="dialog-head">
          {icon ?? <TriangleAlert className="icon warn" aria-hidden />}
          <h2>{title}</h2>
        </div>
        {children}
        <div className="dialog-buttons">
          <button type="button" className="ghost" data-testid={`${testid}-cancel`} ref={cancel} disabled={busy} onClick={onClose}>
            {t("common.cancel")}
          </button>
          {extra && (
            <button type="button" data-testid={`${testid}-extra`} disabled={busy} onClick={extra.run}>
              {extra.label}
            </button>
          )}
          {confirm !== null && (
            <button type="button" className="primary" data-testid={`${testid}-confirm`} disabled={busy || !canConfirm} onClick={onConfirm}>
              {confirm}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
