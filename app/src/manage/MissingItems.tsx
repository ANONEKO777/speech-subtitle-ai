import { useState } from "react";
import type { Backend } from "../api/client";
import { useT } from "../i18n/I18nProvider";
import { type Said, said, word } from "../i18n/notice";
import { cancelDownload, downloadProfileAssets } from "./api";
import { isActive, latestByAsset, overall } from "./downloads";
import { bytes } from "./format";
import { JobRow } from "./JobRow";
import { localBuildText, toDownload } from "./localBuild";
import type { MissingAsset } from "./types";
import type { Downloads } from "./useDownloads";

interface Props {
  readonly backend: Backend;
  readonly downloads: Downloads;
  /** What the active profile still lacks. */
  readonly missing: readonly MissingAsset[];
  readonly downloadBytes: number;
  /** The prefix of the test ids: where this list is shown. */
  readonly id: string;
}

/** What the active profile still lacks, one button that fetches all of it, and the progress of that. */
export function MissingItems({ backend, downloads, missing, downloadBytes, id }: Props) {
  const { t, plural, locale } = useT();
  const [started, setStarted] = useState<readonly string[]>([]);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<Said | null>(null);
  const wanted = new Set(missing.map((m) => m.id));
  const latest = new Set([...latestByAsset(downloads.list).values()].map((j) => j.id));
  /* the jobs of this click, and any other download of a missing item that is running or ended in an error */
  const jobs = downloads.list.filter(
    (j) => started.includes(j.id) || (latest.has(j.id) && wanted.has(j.assetId) && (isActive(j) || j.state === "failed")),
  );
  const running = jobs.filter(isActive);
  const fetchable = toDownload(missing);

  const fetchAll = async () => {
    setAsking(true);
    setError(null);
    try {
      setStarted((await downloadProfileAssets(backend)).map((j) => j.id));
      downloads.refresh();
    } catch (e) {
      setError(said(e));
    } finally {
      setAsking(false);
    }
  };

  return (
    <>
      <p data-testid={`${id}-missing-title`}>
        {fetchable.length > 0 ? plural("hw.missingTitle", fetchable.length, { size: bytes(downloadBytes, locale) }) : t("hw.missingBuildTitle")}
      </p>
      <ul className="stages" data-testid={`${id}-missing`}>
        {missing.map((m) => (
          <li key={m.id}>
            {t("hw.missingItem", { id: m.id, kind: m.type === "model" ? t("asset.model") : t("asset.program"), what: m.localBuild ? localBuildText(t) : bytes(m.sizeBytes, locale) })}
          </li>
        ))}
      </ul>
      {running.length === 0 && fetchable.length > 0 && (
        <button type="button" className="primary" data-testid={`${id}-download`} disabled={asking} onClick={() => void fetchAll()}>
          {t("hw.download")}
        </button>
      )}
      {error && (
        <p className="note bad" role="alert" data-testid={`${id}-error`}>
          {word(error, locale)}
        </p>
      )}
      {jobs.length > 0 && (
        <div className="jobs" data-testid={`${id}-jobs`}>
          {jobs.map((j) => (
            <JobRow key={j.id} job={j} testId={`${id}-job-${j.assetId}`} />
          ))}
          {running.length > 0 && (
            <p className="sub" data-testid={`${id}-overall`}>
              {t("hw.overall", { percent: Math.round(overall(jobs).fraction * 100) })}
              <button type="button" className="ghost" onClick={() => running.forEach((j) => void cancelDownload(backend, j.id))}>
                {t("hw.cancelAll")}
              </button>
            </p>
          )}
        </div>
      )}
    </>
  );
}
