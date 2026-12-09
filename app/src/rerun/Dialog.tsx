import { TriangleAlert } from "lucide-react";
import { type ReactNode, useEffect, useRef } from "react";
import { useT } from "../i18n/I18nProvider";
import { useModalKeys } from "./useModalKeys";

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

/**
 * A question before something is done. The focus starts on Cancel, stays inside, and goes back
 * where it was. Its keys never reach the player behind it.
 */
export function Dialog({ title, testid, busy, onClose, confirm, canConfirm, onConfirm, children, icon, extra, phase }: Props) {
  const { t } = useT();
  const root = useRef<HTMLDivElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const keys = useModalKeys({ root, first: cancel, busy, onClose });
  /* a button that becomes disabled or goes away drops the focus to the page, where the player's shortcuts listen */
  useEffect(() => {
    if (busy) root.current?.focus();
  }, [busy]);
  useEffect(() => {
    if (phase !== undefined && !root.current?.contains(document.activeElement)) cancel.current?.focus();
  }, [phase]);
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
      {...keys}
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
