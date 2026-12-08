import { TriangleAlert, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { useT } from "../i18n/I18nProvider";
import { LinkedText } from "../manage/LinkedText";

/** Why an import or a run failed, above the home screen until it is closed. */
export function ImportErrorBox({
  occasion,
  message,
  detail,
  onSettings,
  onClose,
}: {
  /** Changes with each failure, so that a new one is scrolled into view. */
  occasion: unknown;
  message: string;
  detail: string | null;
  onSettings: (() => void) | null;
  onClose: () => void;
}) {
  const { t } = useT();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.scrollIntoView?.({ block: "nearest" });
  }, [occasion]);
  return (
    <div className="error" role="alert" data-testid="error" ref={box}>
      <TriangleAlert className="icon" aria-hidden />
      <div className="error-body">
        <p data-testid="error-message">
          <LinkedText text={message} />
        </p>
        {detail !== null && (
          <details>
            <summary>{t("errors.details")}</summary>
            <p data-testid="error-detail">
              <LinkedText text={detail} />
            </p>
          </details>
        )}
        {onSettings && (
          <button type="button" data-testid="error-settings" onClick={onSettings}>
            {t("errors.openSettings")}
          </button>
        )}
      </div>
      <button type="button" className="ghost icon-only" data-testid="error-close" title={t("common.close")} aria-label={t("common.close")} onClick={onClose}>
        <X className="icon" aria-hidden />
      </button>
    </div>
  );
}
