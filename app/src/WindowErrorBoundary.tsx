import { TriangleAlert } from "lucide-react";
import { Component, type ReactNode } from "react";
import { useT } from "./i18n/I18nProvider";

/** Catches a render or effect error anywhere below it, so one broken component leaves a way back instead of a blank window. */
export class WindowErrorBoundary extends Component<{ children: ReactNode; reload?: () => void }, { error: Error | null }> {
  override state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: unknown) {
    return { error: error instanceof Error ? error : new Error(String(error)) };
  }

  override render() {
    const { error } = this.state;
    if (error === null) return this.props.children;
    return <WindowFailed error={error} reload={this.props.reload ?? (() => window.location.reload())} />;
  }
}

function WindowFailed({ error, reload }: { error: Error; reload: () => void }) {
  const { t } = useT();
  return (
    <main className="window-failed">
      <div className="error" role="alert" data-testid="window-failed">
        <TriangleAlert className="icon" aria-hidden />
        <div className="error-body">
          <p>{t("errors.windowFailed")}</p>
          <details>
            <summary>{t("errors.details")}</summary>
            <p>{error.message}</p>
          </details>
          <button type="button" data-testid="window-reload" onClick={reload}>
            {t("errors.reload")}
          </button>
        </div>
      </div>
    </main>
  );
}
