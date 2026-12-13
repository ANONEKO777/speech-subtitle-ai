import { useEffect, useState } from "react";
import type { Backend } from "../api/client";
import { sourceLabel, unavailableReason } from "../api/sourceLang";
import type { Target } from "../api/targets";
import { useT } from "../i18n/I18nProvider";
import { languageName } from "../i18n/languageName";
import { type Said, said, word } from "../i18n/notice";
import { type Need, type SupportedSource, fetchSupport } from "./support";

const QWEN3 = "crispasr-qwen3-asr-1.7b";

/** `rec` for a supported pair, `on` for an experimental one: the legend shows the same two. */
type Tone = "rec" | "on";

const LIMITS = ["langs.limit.languages", "langs.limit.chinese", "langs.limit.rated", "langs.limit.font", "langs.limit.track"] as const;

function TargetList({ testId, label, tone, targets }: { testId: string; label: string; tone: Tone; targets: readonly Target[] }) {
  const { locale } = useT();
  if (targets.length === 0) return null;
  return (
    <div className="langs-row" data-testid={testId}>
      <dt>{label}</dt>
      <dd>
        <ul className="langs-chips">
          {targets.map((target) => (
            <li key={target.code} className={`chip-tag ${tone}`} data-code={target.code}>
              {languageName(locale, target)}
            </li>
          ))}
        </ul>
      </dd>
    </div>
  );
}

function SourceCard({ source }: { source: SupportedSource }) {
  const { t, locale } = useT();
  const ready = source.reason === null;
  const needText = (need: Need): string => {
    if (need === "gpu") return t("langs.need.gpu");
    return source.engine === QWEN3 ? t("langs.need.qwen3") : t("langs.need.engine", { engine: source.engine ?? "" });
  };
  const defaultTarget = source.targets.find((target) => target.code === source.defaultTarget) ?? { code: source.defaultTarget };
  return (
    <article className="card manage-card langs-card" data-testid={`langs-source-${source.code}`} data-ready={ready} aria-labelledby={`langs-name-${source.code}`}>
      <div className="langs-head">
        <h3 id={`langs-name-${source.code}`}>{sourceLabel(source.code, t)}</h3>
        {ready ? (
          <span className="chip-state" data-state="installed" data-testid={`langs-ready-${source.code}`}>
            {t("langs.ready")}
          </span>
        ) : (
          <span className="chip-tag warn" data-testid={`langs-not-ready-${source.code}`}>
            {t("langs.notReady")}
          </span>
        )}
      </div>
      {!ready && (
        <p className="note bad" data-testid={`langs-reason-${source.code}`}>
          {unavailableReason(source.reason, t)}
        </p>
      )}
      <dl className="langs-list">
        <TargetList testId={`langs-supported-${source.code}`} label={t("langs.supported")} tone="rec" targets={source.targets.filter((target) => !target.experimental)} />
        <TargetList testId={`langs-experimental-${source.code}`} label={t("langs.experimental")} tone="on" targets={source.targets.filter((target) => target.experimental)} />
        <div className="langs-row">
          <dt>{t("langs.default")}</dt>
          <dd data-testid={`langs-default-${source.code}`}>{languageName(locale, defaultTarget)}</dd>
        </div>
        <div className="langs-row">
          <dt>{t("langs.needs")}</dt>
          <dd data-testid={`langs-needs-${source.code}`}>
            {source.needs.length === 0 ? (
              t("langs.needs.none")
            ) : (
              <ul className="langs-needs">
                {source.needs.map((need) => (
                  <li key={need}>{needText(need)}</li>
                ))}
              </ul>
            )}
          </dd>
        </div>
      </dl>
    </article>
  );
}

export function SupportSection({ backend }: { backend: Backend }) {
  const { t, locale } = useT();
  const [sources, setSources] = useState<readonly SupportedSource[] | null>(null);
  const [error, setError] = useState<Said | null>(null);
  useEffect(() => {
    void fetchSupport(backend).then(setSources, (e: unknown) => setError(said(e)));
  }, [backend]);
  return (
    <section className="panel" data-testid="langs-section" aria-labelledby="langs-title">
      <div className="panel-head">
        <div>
          <h2 id="langs-title">{t("langs.title")}</h2>
          <p className="muted">{t("langs.hint")}</p>
        </div>
      </div>
      {error && (
        <p className="note bad" role="alert" data-testid="langs-error">
          {word(error, locale)}
        </p>
      )}
      {sources?.map((source) => <SourceCard key={source.code} source={source} />)}
      {sources && (
        <>
          <div className="card manage-card" data-testid="langs-legend">
            <h3>{t("langs.legend.title")}</h3>
            <ul className="langs-notes">
              <li>
                <span className="chip-tag rec">{t("langs.supported")}</span> {t("langs.legend.supported")}
              </li>
              <li>
                <span className="chip-tag on">{t("langs.experimental")}</span> {t("langs.legend.experimental")}
              </li>
              <li>{t("langs.legend.missing")}</li>
            </ul>
          </div>
          <div className="card manage-card" data-testid="langs-limits">
            <h3>{t("langs.limitsTitle")}</h3>
            <ul className="langs-notes">
              {LIMITS.map((key) => (
                <li key={key}>{t(key)}</li>
              ))}
            </ul>
          </div>
        </>
      )}
    </section>
  );
}
