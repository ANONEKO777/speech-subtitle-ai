import { TriangleAlert } from "lucide-react";
import { useEffect } from "react";
import type { Backend } from "../api/client";
import { useT } from "../i18n/I18nProvider";
import { isActive } from "./downloads";
import { MissingItems } from "./MissingItems";
import type { Setup } from "./types";
import { useDownloads } from "./useDownloads";

/** On the home screen of a machine that is not set up: what is missing, and the button that fetches it. */
export function SetupCard({ backend, setup, onChanged }: { backend: Backend; setup: Setup; onChanged: () => void }) {
  const { t } = useT();
  const downloads = useDownloads(backend);
  const ended = downloads.list.filter((j) => !isActive(j)).map((j) => `${j.id}:${j.state}`).join(",");
  useEffect(() => {
    if (ended !== "") onChanged();
  }, [ended, onChanged]);
  return (
    <div className="home-batch">
      <div className="callout warn" data-testid="setup-card">
        <TriangleAlert className="icon" aria-hidden />
        <div>
          <p>
            <strong>{t("setup.title")}</strong>
          </p>
          <p>{t("setup.hint")}</p>
          <MissingItems backend={backend} downloads={downloads} missing={setup.missing} downloadBytes={setup.downloadBytes} id="setup" />
        </div>
      </div>
    </div>
  );
}
