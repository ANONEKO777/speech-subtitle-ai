import { Languages, LoaderCircle } from "lucide-react";
import { useState } from "react";
import { type Verdict, askReason, switchLabel } from "../api/detect";
import { CHINESE, SOURCE_LANGS, type SourceLang, type Unavailable, sourceLabel } from "../api/sourceLang";
import { useT } from "../i18n/I18nProvider";
import { Dialog } from "../rerun/Dialog";
import { KeepScript } from "./KeepScript";

interface Props {
  readonly videoName: string;
  /** What the language stands at, or null once the person chose to pick without waiting. */
  readonly verdict: Exclude<Verdict, { readonly kind: "go" }> | null;
  /** The language picked by hand, if any. */
  readonly picked: SourceLang | null;
  readonly unavailable: Unavailable;
  readonly keepScript: boolean;
  readonly onCancel: () => void;
  /** Stops waiting, to pick from the list. */
  readonly onChoose: () => void;
  readonly onStart: (lang: SourceLang, detected: boolean, keepScript: boolean) => void;
}

/** What stands between the import of a new video and its run while the video language is not settled. */
export function LanguageGate({ videoName, verdict, picked, unavailable, keepScript, onCancel, onChoose, onStart }: Props) {
  const { t } = useT();
  const [chosen, setChosen] = useState<SourceLang | null>(null);
  const [keep, setKeep] = useState(keepScript);
  const phase = verdict === null || verdict.kind === "ask" ? "asking" : verdict.kind === "differs" ? "differs" : "detecting";
  const start = (lang: SourceLang, detected = false) => onStart(lang, detected, keep);
  /* the switch is shown wherever a button of this phase can start a Chinese run */
  const mayStartChinese = phase === "asking" ? chosen === CHINESE : verdict?.kind === "differs" && [verdict.picked, verdict.hint.switchTo].includes(CHINESE);

  const ways = {
    detecting: {
      confirm: null,
      onConfirm: () => undefined,
      extra: picked
        ? { label: t("gate.startNow", { source: sourceLabel(picked, t) }), run: () => start(picked) }
        : { label: t("gate.chooseNow"), run: onChoose },
    },
    asking: { confirm: t("gate.start"), onConfirm: () => chosen && start(chosen), extra: undefined },
    differs:
      verdict?.kind === "differs"
        ? {
            confirm: switchLabel(verdict.hint.switchTo, t),
            onConfirm: () => start(verdict.hint.switchTo),
            extra: { label: t("gate.keep", { source: sourceLabel(verdict.picked, t) }), run: () => start(verdict.picked) },
          }
        : { confirm: null, onConfirm: () => undefined, extra: undefined },
  }[phase];

  return (
    <Dialog
      title={t("gate.title")}
      testid="language-gate"
      phase={phase}
      icon={<Languages className="icon" aria-hidden />}
      busy={false}
      onClose={onCancel}
      canConfirm={phase !== "asking" || chosen !== null}
      {...ways}
    >
      <p className="rerun-video">{videoName}</p>
      {phase === "detecting" && (
        <p className="note" role="status">
          <LoaderCircle className="spin icon" aria-hidden />
          {t("detect.running")}
        </p>
      )}
      {verdict?.kind === "differs" && (
        <p className="note warn" role="alert">
          {verdict.hint.text}
        </p>
      )}
      {phase === "asking" && (
        <>
          <p className="note" role="alert">
            {verdict?.kind === "ask" ? askReason(verdict.found, t) : t("gate.choose")}
          </p>
          <fieldset className="gate-choices" aria-label={t("import.source")}>
            {SOURCE_LANGS.map((l) => {
              const why = unavailable[l.code];
              return (
                <label key={l.code} title={why}>
                  <input
                    type="radio"
                    name="gate-lang"
                    data-testid={`gate-lang-${l.code}`}
                    checked={chosen === l.code}
                    disabled={why !== undefined}
                    onChange={() => setChosen(l.code)}
                  />
                  {why === undefined ? t(l.label) : t("import.sourceWhy", { label: t(l.label), why })}
                </label>
              );
            })}
          </fieldset>
        </>
      )}
      {mayStartChinese && <KeepScript checked={keep} onChange={setKeep} />}
    </Dialog>
  );
}
