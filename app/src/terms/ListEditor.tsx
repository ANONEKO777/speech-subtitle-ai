import { Plus, Trash2, X } from "lucide-react";
import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { LanguageInfo } from "../api/client";
import { useT } from "../i18n/I18nProvider";
import { languageName } from "../i18n/languageName";
import { type ListDraft, type RowDraft, LIMITS, rowHas, withRow } from "./draft";

/** Rows drawn at first, and added by each press of "show more": a list of thousands stays quick to open and type in. */
const PAGE = 300;

export type DraftUpdate = (change: (draft: ListDraft) => ListDraft) => void;

interface RowProps {
  readonly row: RowDraft;
  readonly at: number;
  readonly langs: readonly string[];
  /** The name of each column's language, in the language of the window. */
  readonly names: Readonly<Record<string, string>>;
  readonly flagged: boolean;
  readonly onRow: (key: number, patch: Partial<RowDraft>) => void;
  readonly onRemove: (key: number) => void;
}

/** One entry. Memoized, so typing in one row draws that row only, also in a list of hundreds. */
const Row = memo(function Row({ row, at, langs, names, flagged, onRow, onRemove }: RowProps) {
  const { t } = useT();
  const n = at + 1;
  return (
    <tr data-testid={`terms-row-${at}`} data-flagged={flagged}>
      <td className="terms-n">{n}</td>
      <td>
        <input
          className="text-input"
          data-testid={`terms-said-${at}`}
          aria-label={t("terms.row.said", { n })}
          aria-invalid={flagged || undefined}
          placeholder={t("terms.said.placeholder")}
          value={row.said}
          onChange={(e) => onRow(row.key, { said: e.target.value })}
          spellCheck={false}
        />
      </td>
      {langs.map((code) => (
        <td key={code}>
          <input
            className="text-input"
            data-testid={`terms-wanted-${at}-${code}`}
            aria-label={t("terms.row.wanted", { lang: names[code] ?? code, n })}
            value={row.wanted[code] ?? ""}
            onChange={(e) => onRow(row.key, { wanted: { ...row.wanted, [code]: e.target.value } })}
            spellCheck={false}
          />
        </td>
      ))}
      <td>
        <input
          className="text-input"
          data-testid={`terms-note-${at}`}
          aria-label={t("terms.row.note", { n })}
          value={row.note}
          maxLength={LIMITS.note}
          onChange={(e) => onRow(row.key, { note: e.target.value })}
        />
      </td>
      <td className="terms-row-tools">
        <button type="button" className="ghost icon-button" data-testid={`terms-row-delete-${at}`} title={t("terms.row.delete", { n })} aria-label={t("terms.row.delete", { n })} onClick={() => onRemove(row.key)}>
          <Trash2 className="icon" aria-hidden />
        </button>
      </td>
    </tr>
  );
});

interface Props {
  readonly draft: ListDraft;
  readonly update: DraftUpdate;
  /** Every language the app knows, for the column names and the columns that can still be added. */
  readonly languages: readonly LanguageInfo[];
  /** The rows (counting from 1) that the last check refused. */
  readonly flagged: ReadonlySet<number>;
}

/** The table of one list: a row for each term, a column for each language, and a filter above it for a long list. */
export function ListEditor({ draft, update, languages, flagged }: Props) {
  const { t, plural, locale } = useT();
  const [filter, setFilter] = useState("");
  const [limit, setLimit] = useState(PAGE);
  const body = useRef<HTMLTableSectionElement>(null);
  const grew = useRef(false);
  const names = useMemo(
    () => Object.fromEntries(draft.langs.map((code) => [code, languageName(locale, languages.find((l) => l.code === code) ?? { code })])),
    [draft.langs, languages, locale],
  );
  const nameOf = (code: string) => names[code] ?? code;
  const addable = languages.filter((l) => !draft.langs.includes(l.code));

  const onRow = useCallback(
    (key: number, patch: Partial<RowDraft>) => update((d) => ({ ...d, rows: d.rows.map((r) => (r.key === key ? { ...r, ...patch } : r)) })),
    [update],
  );
  const onRemove = useCallback((key: number) => update((d) => ({ ...d, rows: d.rows.filter((r) => r.key !== key) })), [update]);

  const shown = draft.rows.flatMap((row, at) => (rowHas(row, filter) ? [{ row, at }] : []));
  const visible = shown.slice(0, limit);

  /* a row just added is scrolled to and typed in, which a long list would otherwise hide at its end */
  useEffect(() => {
    if (!grew.current) return;
    grew.current = false;
    const input = body.current?.querySelector<HTMLInputElement>("tr:last-child input");
    input?.focus();
    input?.scrollIntoView?.({ block: "nearest" });
  }, [draft.rows.length]);

  return (
    <div className="terms-editor" data-testid="terms-editor">
      <p className="muted terms-hint">{t("terms.editor.hint")}</p>
      <div className="terms-bar">
        <button
          type="button"
          data-testid="terms-add-row"
          onClick={() => {
            grew.current = true;
            setFilter("");
            setLimit(Math.max(limit, draft.rows.length + 1));
            update(withRow);
          }}
        >
          <Plus className="icon" aria-hidden />
          {t("terms.row.add")}
        </button>
        <select
          className="text-input terms-add-lang"
          data-testid="terms-add-lang"
          aria-label={t("terms.lang.add")}
          value=""
          disabled={addable.length === 0}
          onChange={(e) => {
            const code = e.target.value;
            if (code) update((d) => (d.langs.includes(code) ? d : { ...d, langs: [...d.langs, code] }));
          }}
        >
          <option value="">{t("terms.lang.add")}</option>
          {addable.map((l) => (
            <option key={l.code} value={l.code}>
              {languageName(locale, l)}
            </option>
          ))}
        </select>
        <span className="spacer" />
        {draft.rows.length > 8 && (
          <input
            className="text-input terms-filter"
            data-testid="terms-filter"
            type="search"
            aria-label={t("terms.filter")}
            placeholder={t("terms.filter")}
            value={filter}
            onChange={(e) => {
              setFilter(e.target.value);
              setLimit(PAGE);
            }}
          />
        )}
      </div>
      <div className="terms-table-wrap">
        <table className="terms-table" data-testid="terms-table">
          <thead>
            <tr>
              <th className="terms-n">{t("terms.col.n")}</th>
              <th>{t("terms.col.said")}</th>
              {draft.langs.map((code) => (
                <th key={code} data-testid={`terms-col-${code}`}>
                  <span className="terms-col-name">{nameOf(code)}</span>
                  <button
                    type="button"
                    className="ghost icon-button"
                    data-testid={`terms-remove-lang-${code}`}
                    title={t("terms.lang.remove", { lang: nameOf(code) })}
                    aria-label={t("terms.lang.remove", { lang: nameOf(code) })}
                    onClick={() =>
                      update((d) => ({
                        ...d,
                        langs: d.langs.filter((c) => c !== code),
                        rows: d.rows.map((r) => ({ ...r, wanted: Object.fromEntries(Object.entries(r.wanted).filter(([c]) => c !== code)) })),
                      }))
                    }
                  >
                    <X className="icon" aria-hidden />
                  </button>
                </th>
              ))}
              <th>{t("terms.col.note")}</th>
              <th aria-hidden />
            </tr>
          </thead>
          <tbody ref={body}>
            {visible.map(({ row, at }) => (
              <Row key={row.key} row={row} at={at} langs={draft.langs} names={names} flagged={flagged.has(at + 1)} onRow={onRow} onRemove={onRemove} />
            ))}
          </tbody>
        </table>
        {draft.rows.length === 0 && <p className="terms-empty">{t("terms.editor.empty")}</p>}
        {draft.rows.length > 0 && shown.length === 0 && <p className="terms-empty">{t("terms.filter.none")}</p>}
      </div>
      {shown.length > visible.length && (
        <button type="button" className="ghost" data-testid="terms-more" onClick={() => setLimit(limit + PAGE)}>
          {plural("terms.more", shown.length - visible.length)}
        </button>
      )}
    </div>
  );
}
