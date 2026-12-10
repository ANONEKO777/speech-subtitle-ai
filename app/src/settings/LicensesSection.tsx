import { useEffect, useState } from "react";
import type { Backend } from "../api/client";
import { useT } from "../i18n/I18nProvider";
import { fetchFfmpegInApp, fetchLicenses } from "../manage/api";
import { ExternalLink } from "../manage/ExternalLink";
import { shellOs } from "../platform";
import { shortVersion } from "../manage/format";
import type { LicenseEntry } from "../manage/types";
import { type Said, said, word } from "../i18n/notice";

export const PROJECT_URL = "https://github.com/ANONEKO777/speech-subtitle-ai";
const FFMPEG_SOURCE_URL = "https://github.com/FFmpeg/FFmpeg/tree/8dca1586f468bfcbb78ae3ed618af1361d9f140a";
const FFMPEG_BUILD_URL = "https://github.com/BtbN/FFmpeg-Builds";
const FFMPEG_SOURCE_LABEL = "FFmpeg 8dca1586f4";
const FFMPEG_LEGAL_URL = "https://ffmpeg.org/legal.html";
const LGPL_URL = "https://spdx.org/licenses/LGPL-3.0-or-later.html";
const AGPL_URL = "https://spdx.org/licenses/AGPL-3.0-or-later.html";

const LGPL21_URL = "https://spdx.org/licenses/LGPL-2.1-or-later.html";

/** What the Mac app says about FFmpeg: its own copy when the app carries one, else the one the person
 * installed (a build run from the source code). Nothing until the backend has answered. */
function MacFfmpegNotice({ backend }: { backend: Backend }) {
  const { t } = useT();
  const [inApp, setInApp] = useState<boolean | null>(null);
  useEffect(() => {
    void fetchFfmpegInApp(backend).then(setInApp, () => setInApp(null));
  }, [backend]);
  if (inApp === null) return null;
  return inApp ? (
    <p data-testid="ffmpeg-notice">
      {t("lic.ffmpegInApp.a")}
      <ExternalLink href={LGPL21_URL}>LGPL-2.1-or-later</ExternalLink>
      {t("lic.ffmpegInApp.b")}
      <ExternalLink href={FFMPEG_SOURCE_URL}>{FFMPEG_SOURCE_LABEL}</ExternalLink>
      {t("lic.ffmpegInApp.c")}
    </p>
  ) : (
    <p data-testid="ffmpeg-notice">
      {t("lic.ffmpegMac.a")}
      <ExternalLink href={FFMPEG_LEGAL_URL}>ffmpeg.org/legal.html</ExternalLink>
      {t("lic.ffmpegMac.b")}
    </p>
  );
}

function BundledNotice({ backend }: { backend: Backend }) {
  const { t } = useT();
  const os = shellOs();
  return (
    <div className="note" data-testid="bundled-notice">
      <p>
        {t("lic.program.pre")}
        <ExternalLink href={AGPL_URL}>AGPL-3.0-or-later</ExternalLink>
        {t("lic.program.post")}{" "}
        <ExternalLink href={PROJECT_URL} testId="project-source-link">
          {PROJECT_URL}
        </ExternalLink>
      </p>
      {os === "macos" ? (
        <MacFfmpegNotice backend={backend} />
      ) : os === "linux" ? (
        <p data-testid="ffmpeg-notice">
          {t("lic.ffmpegInApp.a")}
          <ExternalLink href={LGPL_URL}>LGPL-3.0-or-later</ExternalLink>
          {t("lic.ffmpegLinux.b")}
          <ExternalLink href={FFMPEG_SOURCE_URL}>{FFMPEG_SOURCE_LABEL}</ExternalLink>
          {t("lic.ffmpeg.c")}
          <ExternalLink href={FFMPEG_BUILD_URL}>BtbN/FFmpeg-Builds</ExternalLink>
          {t("lic.ffmpegLinux.d")}
        </p>
      ) : (
        <p data-testid="ffmpeg-notice">
          {t("lic.ffmpeg.a")}
          <ExternalLink href={LGPL_URL}>LGPL-3.0-or-later</ExternalLink>
          {t("lic.ffmpeg.b")}
          <ExternalLink href={FFMPEG_SOURCE_URL}>{FFMPEG_SOURCE_LABEL}</ExternalLink>
          {t("lic.ffmpeg.c")}
          <ExternalLink href={FFMPEG_BUILD_URL}>BtbN/FFmpeg-Builds</ExternalLink>
          {t("lic.ffmpeg.d")}
        </p>
      )}
    </div>
  );
}

export function LicensesSection({ backend }: { backend: Backend }) {
  const { t, locale } = useT();
  const [entries, setEntries] = useState<readonly LicenseEntry[] | null>(null);
  const [error, setError] = useState<Said | null>(null);
  useEffect(() => {
    void fetchLicenses(backend).then(setEntries, (e: unknown) => setError(said(e)));
  }, [backend]);
  return (
    <section className="panel" data-testid="licenses-section" aria-labelledby="lic-title">
      <div className="panel-head">
        <div>
          <h2 id="lic-title">{t("lic.title")}</h2>
          <p className="muted">{t("lic.hint")}</p>
        </div>
      </div>
      <BundledNotice backend={backend} />
      {error && (
        <p className="note bad" role="alert">
          {word(error, locale)}
        </p>
      )}
      {entries && (
        <div className="table-wrap">
          <table className="inv" data-testid="licenses-table">
            <thead>
              <tr>
                <th>{t("lic.name")}</th>
                <th>{t("lic.version")}</th>
                <th>{t("lic.license")}</th>
                <th>{t("lic.links")}</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((e) => (
                <tr key={e.id} data-testid={`lic-${e.id}`}>
                  <td className="name-cell">
                    <span className="asset-id">{e.id}</span>
                    <span className="sub">{e.type === "model" ? t("asset.model") : t("asset.program")}</span>
                  </td>
                  <td title={e.version}>{shortVersion(e.version)}</td>
                  <td data-testid={`lic-${e.id}-name`}>{e.license}</td>
                  <td>
                    <div className="links">
                      <ExternalLink href={e.licenseUrl} testId={`lic-${e.id}-link`}>
                        {t("lic.fullText")}
                      </ExternalLink>
                      {e.parts.map((p) => (
                        <ExternalLink key={p.id} href={p.url}>
                          {p.id}
                        </ExternalLink>
                      ))}
                      <ExternalLink href={e.sourceUrl}>{t("lic.source")}</ExternalLink>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
