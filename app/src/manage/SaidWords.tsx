import { explain } from "../i18n/explain";
import { useT } from "../i18n/I18nProvider";
import type { Said } from "../i18n/said";

/** The technical text behind a message, closed until someone asks for it. */
export function Detail({ text }: { text: string | null }) {
  const { t } = useT();
  if (text === null) return null;
  return (
    <details>
      <summary>{t("errors.details")}</summary>
      <span>{text}</span>
    </details>
  );
}

/** What the backend said, in the plain words of the window. One block, so a flex row keeps the detail under it. */
export function SaidWords({ said }: { said: Said }) {
  const { locale } = useT();
  const { message, detail } = explain(said, locale);
  return (
    <div>
      {message}
      <Detail text={detail} />
    </div>
  );
}
