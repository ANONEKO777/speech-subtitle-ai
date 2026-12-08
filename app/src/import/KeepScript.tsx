import { useT } from "../i18n/I18nProvider";

interface Props {
  readonly checked: boolean;
  readonly busy?: boolean;
  readonly onChange: (checked: boolean) => void;
}

/** Whether the characters of a Chinese video stay as speech recognition wrote them. */
export function KeepScript({ checked, busy, onChange }: Props) {
  const { t } = useT();
  return (
    <label className="add-sub" title={t("source.keepScriptTitle")}>
      <input type="checkbox" data-testid="keep-script" checked={checked} disabled={busy} onChange={(e) => onChange(e.target.checked)} />
      {t("source.keepScript")}
    </label>
  );
}
