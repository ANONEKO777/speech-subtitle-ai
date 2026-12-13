import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { I18nProvider } from "./i18n/I18nProvider";
import { WindowErrorBoundary } from "./WindowErrorBoundary";
import "./styles.css";
import "./manage.css";
import "./rerun/rerun.css";
import "./editor/retranslate.css";
import "./deletion/deletion.css";
import "./batch/mark.css";
import "./terms/terms.css";
import "./settings/support.css";

const root = document.getElementById("root");
if (!root) throw new Error("missing #root");
createRoot(root).render(
  <StrictMode>
    <I18nProvider>
      <WindowErrorBoundary>
        <App />
      </WindowErrorBoundary>
    </I18nProvider>
  </StrictMode>,
);
