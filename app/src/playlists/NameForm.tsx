import { useState } from "react";
import { useT } from "../i18n/I18nProvider";
import { said, word } from "../i18n/notice";
import { sameName } from "./model";

const NAME_LIMIT = 100;

interface Props {
  readonly initial?: string;
  /** The names of the other lists. */
  readonly others: readonly string[];
  readonly submit: string;
  readonly testid: string;
  /** Rejects with why the name was not taken. */
  readonly onSubmit: (name: string) => Promise<void>;
  readonly onCancel?: () => void;
}

/** A playlist name to make or change. A name another list has is refused before it is sent. */
export function NameForm({ initial = "", others, submit, testid, onSubmit, onCancel }: Props) {
  const { t, locale } = useT();
  const [name, setName] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const taken = others.some((other) => sameName(other, name));
  const shown = taken ? t("playlist.nameTaken") : refused;
  return (
    <form
      className="pl-name"
      onSubmit={(e) => {
        e.preventDefault();
        if (busy || taken || !name.trim()) return;
        setBusy(true);
        onSubmit(name.trim()).then(
          () => setBusy(false),
          (e: unknown) => {
            setBusy(false);
            setRefused(word(said(e), locale));
          },
        );
      }}
    >
      <input
        data-testid={testid}
        aria-label={t("playlist.name")}
        placeholder={t("playlist.name")}
        aria-invalid={shown !== null || undefined}
        maxLength={NAME_LIMIT}
        autoFocus
        value={name}
        onChange={(e) => {
          setName(e.target.value);
          setRefused(null);
        }}
        onKeyDown={(e) => {
          if (e.key !== "Escape" || !onCancel) return;
          e.stopPropagation();
          onCancel();
        }}
      />
      <button type="submit" className="primary" data-testid={`${testid}-submit`} disabled={busy || taken || !name.trim()}>
        {submit}
      </button>
      {onCancel && (
        <button type="button" className="ghost" onClick={onCancel}>
          {t("common.cancel")}
        </button>
      )}
      {shown && (
        <p className="pl-name-error" role="alert" data-testid={`${testid}-error`}>
          {shown}
        </p>
      )}
    </form>
  );
}
