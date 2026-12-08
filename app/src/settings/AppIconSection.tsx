import { useEffect, useRef, useState } from "react";
import { useT } from "../i18n/I18nProvider";
import { word } from "../i18n/notice";
import { type Said, said } from "../i18n/said";
import { isMacShell } from "../platform";
import { PALETTES, chooseAppIcon, readAppIcon } from "./appIcon";

/** How the last choice ended: not saved, or saved with the places that kept the old icon. */
type Outcome = { readonly failed: Said } | { readonly left: readonly Said[] };

export function AppIconSection({ mac = isMacShell() }: { mac?: boolean }) {
  const { t, locale } = useT();
  const [chosen, setChosen] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const picks = useRef(0);

  useEffect(() => {
    const asked = picks.current;
    readAppIcon().then(
      (id) => asked === picks.current && setChosen(id),
      (e: unknown) => asked === picks.current && setOutcome({ failed: said(e) }),
    );
  }, []);

  const pick = (id: string) => {
    const mine = ++picks.current;
    setChosen(id);
    setOutcome(null);
    chooseAppIcon(id).then(
      (left) => mine === picks.current && setOutcome({ left }),
      async (e: unknown) => {
        const kept = await readAppIcon().catch(() => null);
        if (mine !== picks.current) return;
        setChosen(kept);
        setOutcome({ failed: said(e) });
      },
    );
  };

  return (
    <section className="panel" data-testid="icon-section" aria-labelledby="icon-title">
      <div className="panel-head">
        <div>
          <h2 id="icon-title">{t("appicon.title")}</h2>
          <p className="muted">{t("appicon.hint")}</p>
        </div>
      </div>
      <div className="card manage-card">
        <fieldset className="icon-choices">
          <legend>{t("appicon.label")}</legend>
          {PALETTES.map((palette) => (
            <label key={palette.id} className="icon-choice" data-testid={`icon-${palette.id}`}>
              <input type="radio" name="app-icon" value={palette.id} checked={chosen === palette.id} onChange={() => pick(palette.id)} />
              <img src={palette.art} alt="" width={64} height={64} />
              <span>{t(palette.name)}</span>
              {palette.isDefault && <span className="sub">{t("appicon.default")}</span>}
            </label>
          ))}
        </fieldset>
        <p className="sub" data-testid="icon-note">
          {t(mac ? "appicon.noteMac" : "appicon.noteWindows")}
        </p>
        {outcome && "failed" in outcome && (
          <p className="note bad" role="alert" data-testid="icon-error">
            {word(outcome.failed, locale)}
          </p>
        )}
        {outcome && "left" in outcome && outcome.left.length === 0 && (
          <p className="note ok" role="status" data-testid="icon-saved">
            {t("appicon.saved")}
          </p>
        )}
        {outcome && "left" in outcome && outcome.left.length > 0 && (
          <div className="note warn" role="alert" data-testid="icon-partly">
            <div>
              <p>{t("appicon.partly")}</p>
              {outcome.left.map((problem) => (
                <p key={problem.text}>{word(problem, locale)}</p>
              ))}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
