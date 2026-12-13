import { BookMarked, Cpu, FileBadge, Globe, HardDrive, Languages, Palette, RefreshCw, Sparkles } from "lucide-react";
import { useState } from "react";
import type { Backend } from "../api/client";
import { useT } from "../i18n/I18nProvider";
import type { PlainKey } from "../i18n";
import { useDownloads } from "../manage/useDownloads";
import { ModelsSection } from "../models-page/ModelsSection";
import { StorageCard } from "../models-page/StorageCard";
import { isLinuxShell } from "../platform";
import { TermsSection } from "../terms/TermsSection";
import type { TermsEditor } from "../terms/useTermsEditor";
import { AppIconSection } from "./AppIconSection";
import { HardwareSection } from "./HardwareSection";
import { LanguageSection } from "./LanguageSection";
import { LicensesSection } from "./LicensesSection";
import { LlmSection } from "./LlmSection";
import { SupportSection } from "./SupportSection";
import { UpdateSection } from "./UpdateSection";
import type { Updates } from "./useUpdates";

export type Section = "models" | "hardware" | "llm" | "languages" | "licenses" | "update" | "language" | "icon" | "terms";

type NavItem = { id: Section; icon: typeof Cpu; key: PlainKey };

/** The icon color is not offered on Linux: the desktop draws the icon of the app's menu entry. */
const SECTIONS: readonly NavItem[] = [
  { id: "models", key: "settings.nav.models", icon: HardDrive },
  { id: "hardware", key: "hw.title", icon: Cpu },
  { id: "llm", key: "llm.title", icon: Sparkles },
  { id: "languages", key: "langs.nav", icon: Globe },
  { id: "terms", key: "terms.title", icon: BookMarked },
  { id: "licenses", key: "lic.title", icon: FileBadge },
  { id: "update", key: "update.title", icon: RefreshCw },
  { id: "language", key: "language.nav", icon: Languages },
  { id: "icon", key: "appicon.nav", icon: Palette },
];

interface Props {
  readonly backend: Backend;
  readonly updates: Updates;
  readonly initial?: Section;
  /** The term list being edited, kept by the window so that leaving the settings does not lose it. */
  readonly termsEditor?: TermsEditor;
}

export function SettingsPage({ backend, updates, initial = "models", termsEditor }: Props) {
  const { t } = useT();
  const [section, setSection] = useState<Section>(initial);
  const [folderKey, setFolderKey] = useState(0);
  const downloads = useDownloads(backend);
  return (
    <div className="settings-page" data-testid="settings-page">
      <nav className="settings-nav" aria-label={t("settings.title")}>
        <h1>{t("settings.title")}</h1>
        {SECTIONS.filter((item) => item.id !== "icon" || !isLinuxShell()).map((item) => {
          const { id, icon: Icon } = item;
          return (
            <button
              key={id}
              type="button"
              className="nav-item"
              aria-current={section === id ? "page" : undefined}
              data-testid={`section-${id}`}
              onClick={() => setSection(id)}
            >
              <Icon className="icon" aria-hidden />
              {t(item.key)}
              {id === "terms" && section !== id && termsEditor?.unsaved && (
                <span className="nav-unsaved" role="img" data-testid="terms-unsaved" aria-label={t("terms.nav.unsaved")} title={t("terms.nav.unsaved")} />
              )}
            </button>
          );
        })}
      </nav>
      <div className="settings-body">
        {section === "models" && (
          <>
            <StorageCard backend={backend} onChanged={() => setFolderKey((k) => k + 1)} />
            <ModelsSection key={folderKey} backend={backend} downloads={downloads} />
          </>
        )}
        {section === "hardware" && <HardwareSection backend={backend} downloads={downloads} onOpenLlm={() => setSection("llm")} />}
        {section === "llm" && <LlmSection backend={backend} />}
        {section === "languages" && <SupportSection backend={backend} />}
        {section === "terms" && <TermsSection backend={backend} editor={termsEditor} />}
        {section === "licenses" && <LicensesSection backend={backend} />}
        {section === "update" && <UpdateSection updates={updates} />}
        {section === "language" && <LanguageSection backend={backend} />}
        {section === "icon" && <AppIconSection />}
      </div>
    </div>
  );
}
